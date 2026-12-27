"""Scored forecasts, and what looks back on them."""

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import text

from stockme.providers import Prices, Prompt
from stockme.providers.base import Rate
from tests.helpers import (
    EPS_RESULT,
    PaidFake,
    add_event,
    add_result,
    is_judge,
    report_is_out,
    start_run,
)
from tests.helpers import verdict as chances
from tests.price_helpers import move_lock

FAKE = "fake:steady"
PAID = "openrouter:vendor/model"
# Everything that is locked, or belongs to a run.
LOCKED = (
    "forecasts",
    "votes",
    "runs",
    "run_agents",
    "run_documents",
    "agent_calls",
    "results",
    "price_results",
    "earnings_events",
    "price_questions",
)


def is_look_back(prompt: Prompt) -> bool:
    return prompt.schema_name == "look_back"


def explained(cause: str = "not_knowable", **changes: Any) -> str:
    answer = {
        "explanation": "A tax refund decided it. The sales held up as the team had argued.",
        "cause": cause,
        "points": [{"text": "Sales did rise.", "source": "C1"}],
        "ideas": [],
        **changes,
    }
    return json.dumps(answer)


IDEA = {"change": "Ask about taxes.", "agent": "numbers", "effect": "Fewer surprises."}


def answering(
    yes: float, look_back: str | Callable[[Prompt], Any] | None = None
) -> Callable[[Prompt, int], Any]:
    """Judges give this chance, and whoever looks back says this."""

    def answer(prompt: Prompt, _: int) -> Any:
        if is_judge(prompt):
            return chances(yes, 1 - yes)
        if is_look_back(prompt):
            return look_back(prompt) if callable(look_back) else look_back
        return None

    return answer


async def scored(
    client: AsyncClient,
    app: FastAPI,
    *roles: str,
    ticker: str = "EXA",
    model: str = FAKE,
    days_ago: float = 0,
    **result: Any,
) -> dict[str, Any]:
    """A run whose forecast about the estimate is scored. The report was so many days ago."""
    event_id = await add_event(client, ticker)
    run = await start_run(client, event_id, *(roles or ("news", "judge")), model=model)
    await asyncio.wait_for(app.state.runner.wait(run["id"]), 20)
    if days_ago:
        await move_lock(app, run["id"], datetime.now(UTC) - timedelta(days=days_ago, hours=1))
    await report_is_out(app, event_id, timedelta(days=days_ago))
    await add_result(client, event_id, {**EPS_RESULT, **result})
    shown: dict[str, Any] = (await client.get(f"/api/runs/{run['id']}")).json()
    assert shown["forecasts"], shown
    return shown


async def looks(
    client: AsyncClient, run: dict[str, Any], question: str = "eps_beat"
) -> dict[str, Any]:
    response = await client.get(f"/api/looking-back/subjects/{run['event_id']}")
    assert response.status_code == 200, response.text
    [found] = [
        one for one in response.json() if (one["run_id"], one["question"]) == (run["id"], question)
    ]
    return dict(found)


async def press(
    client: AsyncClient, run: dict[str, Any], model: str = FAKE, question: str = "eps_beat"
) -> Response:
    forecast_id = (await looks(client, run, question))["forecast_id"]
    path = f"/api/looking-back/forecasts/{forecast_id}"
    return await client.post(
        path, json={"model": model, "at_most_usd": await _shown(client, path, model)}
    )


async def _shown(client: AsyncClient, path: str, model: str) -> str:
    """What the page names before anybody presses, or 0 if it only says why that is no use."""
    shown = await client.get(f"{path}/cost", params={"model": model})
    return shown.json().get("at_most_usd") or "0"


async def end(app: FastAPI, number: int) -> None:
    await asyncio.wait_for(app.state.look_backs.wait(number), 20)


async def look_back(
    client: AsyncClient, app: FastAPI, run: dict[str, Any], model: str = FAKE
) -> dict[str, Any]:
    response = await press(client, run, model)
    assert response.status_code == 202, response.text
    await end(app, response.json()["id"])
    return await looks(client, run)


async def instruct(app: FastAPI, lineup_id: int, agent: str, instruction: str) -> int:
    """A new version of this team, without the look back that a real one comes from."""
    check = "ALTER TABLE lineups {} TRIGGER lineups_instructed"
    async with app.state.sessions.begin() as session:
        await session.execute(text(check.format("DISABLE")))
        number: int = await session.scalar(
            text(
                "INSERT INTO lineups (name, based_on_id, look_back_id, expected_effect, "
                "instructions) SELECT name, id, 1, 'x', CAST(:told AS jsonb) FROM lineups "
                "WHERE id = :id RETURNING id"
            ),
            {"id": lineup_id, "told": json.dumps([{"agent": agent, "text": instruction}])},
        )
        await session.execute(
            text(
                "INSERT INTO lineup_agents (lineup_id, position, role, model) "
                "SELECT :new, position, role, model FROM lineup_agents WHERE lineup_id = :id"
            ),
            {"id": lineup_id, "new": number},
        )
        await session.execute(text(check.format("ENABLE ALWAYS")))
    return number


async def switch(client: AsyncClient, model: str = FAKE, *, is_on: bool = True) -> dict[str, Any]:
    path = "/api/looking-back/switch"
    body = {"is_on": is_on, "model": model, "at_most_usd": await _shown(client, path, model)}
    response = await client.put(path, json=body)
    assert response.status_code == 200, response.text
    shown: dict[str, Any] = response.json()
    return shown


async def look_around(app: FastAPI) -> list[int]:
    started: list[int] = await app.state.look_backs_by_itself.look_around()
    for number in started:
        await end(app, number)
    return started


async def dump(app: FastAPI) -> dict[str, list[str]]:
    """Every row of what must never change, as text."""
    async with app.state.sessions() as session:
        return {
            table: list(await session.scalars(text(f"SELECT t::text FROM {table} t ORDER BY 1")))
            for table in LOCKED
        }


class Priced(PaidFake):
    """Each call reserves 0.50 and costs 0.20, so a look back has a limit of 1.00."""

    def __init__(self) -> None:
        super().__init__()
        self.highest, self.cost = Decimal("0.50"), Decimal("0.20")

    async def prices(self, model: str) -> Prices:
        return Prices(Rate(request=Decimal("0.20")), Rate(request=self.highest))
