import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text

from stockme.providers import Fake, Offer, Prompt, Reply

ALL_ROLES = ("filings", "news", "numbers", "bull", "bear", "judge", "judge", "judge")
YESTERDAY = (datetime.now(UTC) - timedelta(days=1)).isoformat()
CLAIMS = json.dumps({"claims": [{"text": "Sales rose.", "document": "D1"}]})

# An open run that no task is working on.
COPY_RUN = """
    INSERT INTO runs (event_id, lineup_id, status, budget_usd, eps_basis, currency, started_at)
    SELECT event_id, lineup_id, 'running', 1, eps_basis, currency, started_at
    FROM runs LIMIT 1 RETURNING id
"""


class ScriptedFake(Fake):
    """The fake provider with a price and a delay, which writes down what it was asked.

    It still calls itself free, so its runs need no monthly budget. PaidFake does not.

    `answer` may take over a call: it gets the prompt and the number of the call,
    and returns a text, raises an error, or returns None to leave it to the fake.
    """

    def __init__(self) -> None:
        self.highest = Decimal(0)
        self.cost: Decimal | None = Decimal(0)
        self.delay = 0.0
        self.price_delay = 0.0
        self.answer: Callable[[Prompt, int], Any] = lambda prompt, number: None
        self.prompts: list[Prompt] = []
        self.active = 0
        self.most_active = 0
        self.paid = Decimal(0)
        self.most_at_risk = Decimal(0)

    async def offer(self, model: str, prompt: Prompt) -> Offer:
        await asyncio.sleep(self.price_delay)
        return Offer(self.highest)

    async def ask(self, model: str, prompt: Prompt, offer: Offer) -> Reply:
        self.prompts.append(prompt)
        self.active += 1
        self.most_active = max(self.most_active, self.active)
        self.most_at_risk = max(self.most_at_risk, self.paid + self.active * self.highest)
        try:
            answer = self.answer(prompt, len(self.prompts))
            if asyncio.iscoroutine(answer):
                answer = await answer
            await asyncio.sleep(self.delay)
            text = answer or (await super().ask(model, prompt, offer)).text
            self.paid += self.cost or 0
            return Reply(text, self.cost)
        finally:
            self.active -= 1


class PaidFake(ScriptedFake):
    free = False


def is_judge(prompt: Prompt) -> bool:
    return prompt.schema_name == "verdict"


def verdict(yes: float, no: float) -> str:
    chances = {"yes": yes, "no": no}
    return json.dumps({"reason": "Because.", "eps_beat": chances, "beats_index": chances})


def document(**changes: Any) -> dict[str, Any]:
    return {
        "title": "Quarterly report",
        "url": "https://example.com/report",
        "published_at": YESTERDAY,
        "text": "Sales rose by 4%.",
        **changes,
    }


async def add_event(client: AsyncClient, ticker: str = "EXA", **changes: Any) -> int:
    company = {"name": "Example AG", "ticker": ticker, "country": "DE"}
    company_id = (await client.post("/api/companies", json=company)).json()["id"]
    body = {
        "period": "2027-Q1",
        "report_at": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
        "eps_estimate": "1.4500",
        "eps_basis": "ifrs",
        "currency": "EUR",
        **changes,
    }
    response = await client.post(f"/api/companies/{company_id}/events", json=body)
    assert response.status_code == 201, response.text
    event_id: int = response.json()["id"]
    return event_id


async def add_lineup(client: AsyncClient, *roles: str, model: str = "fake:steady") -> int:
    agents = [{"role": role, "model": model} for role in roles]
    response = await client.post("/api/lineups", json={"name": "Test", "agents": agents})
    assert response.status_code in (200, 201), response.text  # 200: saved before.
    lineup_id: int = response.json()["id"]
    return lineup_id


async def start_run(
    client: AsyncClient, event_id: int, *roles: str, model: str = "fake:steady", **changes: Any
) -> dict[str, Any]:
    lineup_id = await add_lineup(client, *roles, model=model)
    body = {"lineup_id": lineup_id, "documents": [document()], **changes}
    response = await client.post(f"/api/events/{event_id}/runs", json=body)
    assert response.status_code == 202, response.text
    run: dict[str, Any] = response.json()
    return run


EPS_RESULT = {
    "question": "eps_beat",
    "reported_eps": "1.5000",
    "eps_basis": "ifrs",
    "currency": "EUR",
    "source_url": "https://example.com/results",
}
# Added to a result, this corrects the first one of its question.
CORRECTION = {"reason": "A typo", "corrects": 1}
INDEX_RESULT = {
    "question": "beats_index",
    "share_change_pct": "3.25",
    "index_change_pct": "-0.4",
    "source_url": "https://example.com/prices",
}


async def report_is_out(app: FastAPI, event_id: int, ago: timedelta = timedelta(0)) -> None:
    """Moves the report to this moment, so that forecasts locked just before stay in time."""
    async with app.state.sessions.begin() as session:
        await session.execute(
            text("UPDATE earnings_events SET report_at = clock_timestamp() - :ago WHERE id = :id"),
            {"ago": ago, "id": event_id},
        )


async def add_result(client: AsyncClient, event_id: int, body: dict[str, Any]) -> dict[str, Any]:
    response = await client.post(f"/api/events/{event_id}/results", json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result
