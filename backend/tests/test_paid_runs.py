"""Before money is spent: whether a run would count, and whether it could finish.
See docs/specs/032-paid-runs.md."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import text

from stockme.chat.phrases import apart
from stockme.config import Settings
from stockme.main import create_app
from stockme.providers import Anthropic, Prices, ProviderError, Rate
from tests.helpers import PaidFake, ScriptedFake, add_event, add_lineup, document
from tests.price_helpers import LAST_DAY, FakeCloses, add_microsoft, ask_price

PAID = "openrouter:vendor/model"
REPEAT = "Only the first one counts, so another run will not be scored"


class Priced(PaidFake):
    """Usually 0.0015 USD for what an agent writes, and nothing for what it reads."""

    def __init__(self) -> None:
        super().__init__()
        self.completion = Decimal("0.000001")
        self.trouble: ProviderError | None = None

    async def prices(self, model: str) -> Prices:
        if self.trouble:
            raise self.trouble
        rate = Rate(completion=self.completion)
        return Prices(rate, rate)


@pytest.fixture
def paid() -> Priced:
    return Priced()


@pytest.fixture
async def app(settings: Settings, fake: ScriptedFake, paid: Priced) -> AsyncIterator[FastAPI]:
    closes = FakeCloses()
    closes.put(LAST_DAY, "420")
    app = create_app(settings, {"fake": fake, "openrouter": paid}, closes=closes)
    async with app.router.lifespan_context(app):
        app.state.runner.tools = replace(app.state.runner.tools, pauses=(0.0, 0.0))
        yield app


def agents(*judges: str) -> list[dict[str, str]]:
    return [{"role": "judge", "model": model} for model in judges]


class Subject:
    """A report or a price question, asked about in the same way."""

    def __init__(self, client: AsyncClient, app: FastAPI, kind: str, id: int) -> None:
        self.client, self.app, self.kind, self.id = client, app, kind, id

    async def check(self, *judges: str) -> dict[str, Any]:
        if self.kind == "report":
            draft = {"event_id": self.id, "lineup": {"name": "Draft", "agents": agents(*judges)}}
            body = {"message": "", "draft": draft, "documents": [{"text_bytes": 100}]}
            response = await self.client.post("/api/chat", json=body)
        else:
            path = f"/api/price-questions/{self.id}/estimate"
            response = await self.client.post(path, json={"agents": agents(*judges)})
        assert response.status_code == 200, response.text
        answer: dict[str, Any] = response.json()
        return answer

    async def word(self, *judges: str) -> tuple[str, bool] | None:
        counting = (await self.check(*judges))["counting"]
        return counting and (counting["word"], counting["needs_confirmation"])

    async def start(self, *judges: str, **more: Any) -> Response:
        body = {"name": "Test", "agents": agents(*judges)}
        lineup = await self.client.post("/api/lineups", json=body)
        body = {"lineup_id": lineup.json()["id"], "documents": [document()], **more}
        path = "events" if self.kind == "report" else "price-questions"
        return await self.client.post(f"/api/{path}/{self.id}/runs", json=body)

    async def finish(self, response: Response) -> dict[str, Any]:
        assert response.status_code == 202, response.text
        await self.app.state.runner.wait(response.json()["id"])
        run: dict[str, Any] = (await self.client.get(f"/api/runs/{response.json()['id']}")).json()
        return run


@pytest.fixture(params=["report", "question"])
async def subject(request: pytest.FixtureRequest, client: AsyncClient, app: FastAPI) -> Subject:
    assert (await client.put("/api/budget", json={"limit_usd": "100"})).status_code == 200
    if request.param == "report":
        return Subject(client, app, "report", await add_event(client))
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    return Subject(client, app, "question", question["id"])


# 1. Only the first run counts


async def test_a_paid_repeat_needs_a_confirmation(subject: Subject, paid: Priced) -> None:
    assert await subject.word(PAID) == ("first", False)
    await subject.finish(await subject.start(PAID))
    asked = len(paid.prompts)

    check = await subject.check(PAID)
    assert check["can_start"]  # A hurdle for the page, not an obstacle.
    counting = check["counting"]
    assert (counting["word"], counting["needs_confirmation"]) == ("already_locked", True)
    assert f"for this {subject.kind}. {REPEAT}" in counting["text"]
    assert "it usually costs less than $0.01" in counting["text"]

    refused = await subject.start(PAID)
    assert refused.status_code == 409
    assert REPEAT in refused.json()["detail"]
    assert "confirm_unscored" in refused.json()["detail"]
    assert len(paid.prompts) == asked

    again = await subject.finish(await subject.start(PAID, confirm_unscored=True))
    scorings = [forecast["scoring"]["not_scored_because"] for forecast in again["forecasts"]]
    assert set(scorings) == {"not_first_run"}  # As it was said.
    # Another version is a first one.
    assert await subject.word(PAID, PAID) == ("first", False)
    assert (await subject.start(PAID, PAID)).status_code == 202


async def test_a_free_repeat_only_gets_the_note(subject: Subject) -> None:
    assert await subject.word("fake:one") is None
    await subject.finish(await subject.start("fake:one"))
    counting = (await subject.check("fake:one"))["counting"]
    assert (counting["word"], counting["needs_confirmation"]) == ("already_locked", False)
    assert counting["text"].endswith("so another run will not be scored.")
    await subject.finish(await subject.start("fake:one"))


async def test_one_paid_agent_is_enough(subject: Subject) -> None:
    mixed = ("fake:one", PAID)
    await subject.finish(await subject.start(*mixed))
    assert await subject.word(*mixed) == ("already_locked", True)
    assert (await subject.start(*mixed)).status_code == 409


async def test_two_starts_at_once_pay_once(subject: Subject, paid: Priced) -> None:
    gate = asyncio.Event()

    async def wait(*_: object) -> None:
        await gate.wait()

    paid.answer = wait
    starts = await asyncio.gather(*(subject.start(PAID) for _ in range(5)))
    assert sorted(response.status_code for response in starts) == [202, 409, 409, 409, 409]
    refused = next(response for response in starts if response.status_code == 409)
    assert "is already on. Only the first forecast to lock counts" in refused.json()["detail"]
    assert await subject.word(PAID) == ("running", True)
    gate.set()
    await subject.finish(next(r for r in starts if r.status_code == 202))
    assert await subject.word(PAID) == ("already_locked", True)


async def test_a_run_without_a_forecast_was_not_the_first(subject: Subject, paid: Priced) -> None:
    paid.answer = lambda *_: "no answer"
    assert (await subject.finish(await subject.start(PAID)))["status"] == "failed"
    assert await subject.word(PAID) == ("first", False)
    paid.answer = lambda *_: None
    assert (await subject.finish(await subject.start(PAID)))["status"] == "done"


async def test_the_other_question_about_a_report_still_counts(
    client: AsyncClient, app: FastAPI
) -> None:
    await client.put("/api/budget", json={"limit_usd": "100"})
    report = Subject(client, app, "report", await add_event(client, eps_estimate=None))
    await report.finish(await report.start(PAID))
    assert await report.word(PAID) == ("already_locked", True)
    await client.patch(f"/api/events/{report.id}", json={"eps_estimate": "1.45"})
    counting = (await report.check(PAID))["counting"]
    assert (counting["word"], counting["needs_confirmation"]) == ("partly", False)
    assert "only the forecast about whether the EPS beats the estimate" in counting["text"]
    run = await report.finish(await report.start(PAID))
    scorings = {f["question"]: f["scoring"]["not_scored_because"] for f in run["forecasts"]}
    assert scorings == {"eps_beat": "not_reported_yet", "beats_index": "not_first_run"}


async def test_a_question_that_an_open_run_asks_as_well(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    await client.put("/api/budget", json={"limit_usd": "100"})
    report = Subject(client, app, "report", await add_event(client, eps_estimate=None))
    gate = asyncio.Event()

    async def wait(*_: object) -> None:
        await gate.wait()

    paid.answer = wait
    first = await report.start(PAID)
    await client.patch(f"/api/events/{report.id}", json={"eps_estimate": "1.45"})
    counting = (await report.check(PAID))["counting"]
    assert (counting["word"], counting["needs_confirmation"]) == ("partly", False)
    assert "is on, and it asks as well whether the share beats the index." in counting["text"]
    assert "only the forecast about whether the EPS beats the estimate is sure" in counting["text"]
    second = await report.start(PAID)
    gate.set()
    await report.finish(first)
    run = await report.finish(second)
    scorings = {f["question"]: f["scoring"]["not_scored_because"] for f in run["forecasts"]}
    assert scorings["eps_beat"] == "not_reported_yet"


async def test_it_warns_if_the_source_says_that_the_report_is_out(
    client: AsyncClient, app: FastAPI
) -> None:
    await client.put("/api/budget", json={"limit_usd": "100"})
    ours = datetime.now(UTC) + timedelta(days=3)
    report = Subject(client, app, "report", await add_event(client, report_at=ours.isoformat()))

    async def source_says(day: datetime) -> None:
        async with app.state.sessions.begin() as session:
            await session.execute(
                text(
                    "INSERT INTO estimate_snapshots (company_id, source, period, report_date) "
                    "VALUES (1, 'finnhub-earnings', '2027-Q1', :day)"
                ),
                {"day": day.date()},
            )

    await source_says(ours - timedelta(days=1.5))  # Still ahead, so a run can be in time.
    assert await report.word(PAID) == ("first", False)
    day = ours - timedelta(days=5)
    await source_says(day)
    for model in (PAID, "fake:one"):
        check = await report.check(model)
        assert check["can_start"]
        counting = check["counting"]
        assert (counting["word"], counting["needs_confirmation"]) == ("time_disputed", False)
        assert f"this report came on {day.date()}" in counting["text"]
    run = await report.finish(await report.start(PAID))
    why = {forecast["scoring"]["not_scored_because"] for forecast in run["forecasts"]}
    assert why == {"time_disputed"}  # As it was said.


async def test_the_reply_does_not_say_that_a_blocked_run_counts(client: AsyncClient) -> None:
    event_id = await add_event(client)
    draft = {"event_id": event_id, "lineup": {"name": "Draft", "agents": agents(PAID)}}
    for message in ("", "make it 2 judges"):
        answer = await client.post("/api/chat", json={"message": message, "draft": draft})
        assert not answer.json()["can_start"]  # Without a monthly budget.
        assert "This cannot start" in answer.json()["reply"]
        assert "run that counts" not in answer.json()["reply"]
    await client.put("/api/budget", json={"limit_usd": "100"})
    answer = await client.post("/api/chat", json={"message": "", "draft": draft})
    assert "This is the run that counts" in answer.json()["reply"]


# 2. A run that its budget would stop


async def test_a_run_above_its_budget_does_not_start(subject: Subject, paid: Priced) -> None:
    paid.completion = Decimal("0.001")  # 1.50 USD for each agent, and a run may spend 2.
    assert (await subject.check(PAID))["can_start"]
    check = await subject.check(PAID, PAID)
    assert (check["can_start"], check["blocked_by"]) == (False, "over_run_budget")
    for part in ("about $3.00", "$2.00 at most", "fewer judges", "a higher RUN_BUDGET_USD"):
        assert part in check["reason"]
    assert check["estimate"]["warnings"] == [] or subject.kind == "question"

    refused = await subject.start(PAID, PAID, confirm_unscored=True)
    assert refused.status_code == 409
    assert "a higher RUN_BUDGET_USD" in refused.json()["detail"]
    assert paid.prompts == []
    # A request can lower the budget, and then that one counts.
    lowered = await subject.start(PAID, budget_usd="1.49")
    assert lowered.status_code == 409
    said = lowered.json()["detail"]
    assert "about $1.50, but this request lets it spend $1.49 at most" in said
    assert said.endswith(
        "What helps: cheaper models, fewer documents, or a higher budget_usd in the request"
    )
    assert (await subject.start(PAID, budget_usd="1.51")).status_code == 202


@pytest.mark.parametrize(
    ("usual", "budget", "said"),
    [
        ("2.004", "2.00", ("$2.004", "$2.00")),
        ("2.00000001", "2", ("$2.00000001", "$2.00")),
        ("2.01", "2.00", ("$2.01", "$2.00")),
        ("0.008", "0.005", ("$0.008", "$0.005")),
        ("1234.5", "2", ("$1,234.50", "$2.00")),
    ],
)
def test_two_amounts_never_look_the_same(usual: str, budget: str, said: tuple[str, str]) -> None:
    assert apart(Decimal(usual), Decimal(budget)) == said


async def test_the_real_documents_count_at_the_start(settings: Settings) -> None:
    anthropic = Anthropic(SecretStr("never-sent"))
    app = create_app(settings, {"anthropic": anthropic})
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app)
        async with AsyncClient(transport=transport, base_url="http://localhost") as client:
            await client.put("/api/budget", json={"limit_usd": "100"})
            event_id = await add_event(client)
            lineup_id = await add_lineup(client, "judge", model="anthropic:claude-opus-5-6")
            body = {"lineup_id": lineup_id, "documents": [document(text="x" * 1_000_000)] * 2}
            response = await client.post(f"/api/events/{event_id}/runs", json=body)
    assert response.status_code == 409
    assert "This run usually costs about $2." in response.json()["detail"]


async def test_a_model_that_can_never_be_used_stops_the_start(
    subject: Subject, paid: Priced
) -> None:
    paid.trouble = ProviderError("No such model", cost_usd=Decimal(0))
    refused = await subject.start("fake:one", PAID)
    assert (refused.status_code, refused.json()["detail"]) == (409, "No such model")
    # A price list that is away for a moment does not. The calls need a price themselves.
    paid.trouble = ProviderError("Not there", cost_usd=Decimal(0), retry=True)
    assert (await subject.start("fake:one", PAID)).status_code == 202


# 3. Models that think


async def test_thinking_counts_in_the_estimate(settings: Settings, fake: ScriptedFake) -> None:
    app = create_app(settings, {"fake": fake, "anthropic": Anthropic(SecretStr("never-sent"))})
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client,
    ):
        report = Subject(client, app, "report", await add_event(client))
        estimate = (await report.check("anthropic:claude-opus-5-6"))["estimate"]
        said = " ".join(estimate["assumptions"])
        # 4,000 tokens at 20 USD per million are 0.08. The short prompt is on top.
        assert Decimal("0.08") < Decimal(estimate["estimated_usd"]) < Decimal("0.085")
        assert "usually writes about 5 pages. Its thinking counts" in said
        assert "nobody has measured yet" in said
        assert "about 2 pages" not in said
        mixed = (await report.check("anthropic:claude-opus-5-6", "fake:one"))["estimate"]
        assert "An agent usually writes about 2 pages." in mixed["assumptions"]
