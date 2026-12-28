"""Forecasts that start by themselves: which, once each, for how much, and what was missed.
See docs/specs/044-forecasts-by-itself.md."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from stockme.by_itself import loop, outlook
from stockme.by_itself.windows import Window
from stockme.chat.estimate import DocumentSize
from stockme.config import Settings
from stockme.db import (
    NO_AMOUNT,
    NOT_SWITCHED_ON,
    ROW_NEVER_CHANGES,
    TOLD_ALONE,
    error_code,
)
from stockme.main import create_app
from stockme.models import Country
from stockme.providers import Prices, ProviderError, Rate
from stockme.questions.calendar import EXCHANGES
from tests.helpers import (
    EPS_RESULT,
    PaidFake,
    ScriptedFake,
    add_event,
    add_lineup,
    add_result,
    document,
    report_is_out,
)
from tests.look_back_helpers import instruct
from tests.price_helpers import (
    LAST_DAY,
    FakeCloses,
    add_microsoft,
    every_day_one_percent,
    let_the_day_end,
)
from tests.test_price_history import store

PAID = "openrouter:vendor/model"
TEAM = ("news", "judge", "judge")
SOON = timedelta(hours=4)  # Before a report: inside its window, and past the wait for news.


class Priced(PaidFake):
    """Each call costs at most 0.10 and usually 0.05."""

    def __init__(self) -> None:
        super().__init__()
        self.highest, self.cost = Decimal("0.10"), Decimal("0.05")
        self.per_token = Decimal(0)
        self.trouble: ProviderError | None = None

    async def prices(self, model: str) -> Prices:
        if self.trouble:
            raise self.trouble
        return Prices(
            Rate(prompt=self.per_token, request=self.highest / 2),
            Rate(prompt=self.per_token, request=self.highest),
        )


@pytest.fixture
def paid() -> Priced:
    return Priced()


@pytest.fixture
def closes() -> FakeCloses:
    closes = FakeCloses()
    closes.put(LAST_DAY, "420")
    return closes


def make(settings: Settings, fake: ScriptedFake, paid: Priced, closes: FakeCloses) -> FastAPI:
    return create_app(settings, {"fake": fake, "openrouter": paid}, closes=closes)


@pytest.fixture
async def app(
    settings: Settings, fake: ScriptedFake, paid: Priced, closes: FakeCloses
) -> AsyncIterator[FastAPI]:
    app = make(settings, fake, paid, closes)
    async with app.router.lifespan_context(app):
        app.state.runner.tools = replace(app.state.runner.tools, pauses=(0.0, 0.0))
        yield app


class Weekend:
    """The time between two weeks, laid around this moment. Tests run on every day."""

    def __init__(self) -> None:
        now = datetime.now(UTC)
        self.window = Window(now - timedelta(hours=3), now + timedelta(hours=2), now.date())

    def __call__(self, *_: object) -> Iterator[tuple[date, Window]]:
        yield LAST_DAY, self.window


@pytest.fixture
def weekend(monkeypatch: pytest.MonkeyPatch) -> Weekend:
    weekend = Weekend()
    monkeypatch.setattr(outlook, "weeks", weekend)
    return weekend


async def execute(app: FastAPI, statement: str, **values: Any) -> None:
    async with app.state.sessions.begin() as session:
        await session.execute(text(statement), values)


async def something_to_read(app: FastAPI, company_id: int = 1) -> None:
    await execute(
        app,
        "INSERT INTO source_documents (company_id, source, source_id, version, kind, title, url, "
        "text, published_at, fetched_at) VALUES (:id, 'made-up', '1', 1, 'news', 'Sales', "
        "'https://x.example', 'Sales rose.', now(), now())",
        id=company_id,
    )


async def add_report(
    client: AsyncClient, app: FastAPI, ticker: str = "EXA", ahead: timedelta = SOON, **changes: Any
) -> int:
    """With a document to read."""
    report_at = (datetime.now(UTC) + ahead).isoformat()
    event_id = await add_event(client, ticker, report_at=report_at, **changes)
    await something_to_read(
        app, (await client.get(f"/api/events/{event_id}")).json()["company"]["id"]
    )
    return event_id


async def cost(
    client: AsyncClient, team: int, alone: int | None = None, kind: str = "earnings"
) -> dict[str, Any]:
    params = {"team": team, **({"one_model": alone} if alone else {})}
    response = await client.get(f"/api/by-itself/{kind}/cost", params=params)
    assert response.status_code == 200, response.text
    shown: dict[str, Any] = response.json()
    return shown


async def press(
    client: AsyncClient, team: int, alone: int | None = None, kind: str = "earnings", **changes: Any
) -> Response:
    """With the amount that the page shows."""
    most = (await cost(client, team, alone, kind))["at_most_usd"]
    seen = (await show(client, kind))["number"]
    body = {"is_on": True, "team": team, "one_model": alone, "at_most_usd": most, "seen": seen}
    body |= changes
    return await client.put(f"/api/by-itself/{kind}", json=body)


async def switch(
    client: AsyncClient,
    *roles: str,
    model: str = "fake:steady",
    alone: bool = False,
    kind: str = "earnings",
    **changes: Any,
) -> dict[str, Any]:
    team = await add_lineup(client, *(roles or TEAM), model=model)
    one = await add_lineup(client, "judge", model=model) if alone else None
    response = await press(client, team, one, kind, **changes)
    assert response.status_code == 200, response.text
    shown: dict[str, Any] = response.json()
    return shown


async def look(app: FastAPI) -> int | None:
    """One look around, and the end of what it has started."""
    run_id: int | None = await app.state.forecasts_by_itself.look_around()
    if run_id is not None:
        await asyncio.wait_for(app.state.runner.wait(run_id), 20)
    return run_id


async def show(client: AsyncClient, kind: str = "earnings") -> dict[str, Any]:
    response = await client.get(f"/api/by-itself/{kind}")
    assert response.status_code == 200, response.text
    shown: dict[str, Any] = response.json()
    return shown


async def show_run(client: AsyncClient, run_id: int | None) -> dict[str, Any]:
    run: dict[str, Any] = (await client.get(f"/api/runs/{run_id}")).json()
    return run


async def in_the_way(client: AsyncClient, kind: str = "earnings") -> str | None:
    [planned] = (await show(client, kind))["plan"]
    return planned["in_the_way"] and planned["in_the_way"]["reason"]


async def on_for(app: FastAPI, time: timedelta) -> None:
    """As if all that is there had been there for that much longer."""
    for table in ("companies", "earnings_events"):
        await execute(app, f"UPDATE {table} SET created_at = created_at - :time", time=time)
    trigger = "ALTER TABLE forecast_switches {} TRIGGER forecast_switches_never_change"
    await execute(app, trigger.format("DISABLE"))
    await execute(app, "UPDATE forecast_switches SET set_at = set_at - :time", time=time)
    await execute(app, trigger.format("ENABLE ALWAYS"))


async def move(app: FastAPI, event_id: int, ahead: timedelta) -> None:
    await execute(
        app,
        "UPDATE earnings_events SET report_at = clock_timestamp() + :ahead WHERE id = :id",
        ahead=ahead,
        id=event_id,
    )


async def set_budget(client: AsyncClient, limit: str = "100") -> None:
    assert (await client.put("/api/budget", json={"limit_usd": limit})).status_code == 200


# 1. What starts


async def test_it_is_off_until_it_is_switched_on(client: AsyncClient, app: FastAPI) -> None:
    await add_report(client, app)
    for kind in ("earnings", "price"):
        assert await show(client, kind) == {
            "is_on": False,
            "team": None,
            "one_model": None,
            "number": None,
            "since": None,
            "at_most_usd": None,
            "plan": [],
            "diary": [],
        }
    assert await look(app) is None


async def test_a_report_gets_one_forecast_that_scores_as_usual(
    client: AsyncClient, app: FastAPI
) -> None:
    event_id = await add_report(client, app)
    shown = await switch(client)
    assert (shown["is_on"], shown["at_most_usd"], shown["diary"]) == (True, None, [])
    [planned] = shown["plan"]
    assert (planned["subject_id"], planned["one_model"], planned["in_the_way"]) == (
        event_id,
        False,
        None,
    )

    run_id = await look(app)
    run = await show_run(client, run_id)
    assert (run["status"], run["by_itself"], run["event_id"]) == ("done", True, event_id)
    assert [d["title"] for d in run["documents"]] == ["Sales"]
    assert {f["question"] for f in run["forecasts"]} == {"eps_beat", "beats_index"}
    [listed] = (await client.get(f"/api/events/{event_id}/runs")).json()
    assert listed["by_itself"]
    assert await look(app) is None  # Once.

    shown = await show(client)
    assert shown["plan"] == []
    [entry] = shown["diary"]
    assert (entry["run_id"], entry["status"], entry["made_up"]) == (run_id, "done", True)
    assert (entry["missed_because"], entry["period"]) == (None, "2027-Q1")

    await report_is_out(app, event_id)
    await add_result(client, event_id, EPS_RESULT)
    scored = {f["question"]: f["scoring"] for f in (await show_run(client, run_id))["forecasts"]}
    assert scored["eps_beat"]["call"] in ("right", "wrong", "no_call")


async def test_a_company_gets_one_price_question_a_week(
    client: AsyncClient, app: FastAPI, weekend: Weekend
) -> None:
    company_id = await add_microsoft(client)
    await something_to_read(app, company_id)
    assert (await switch(client, alone=True, kind="price"))["plan"][0]["subject_id"] is None

    first = await show_run(client, await look(app))
    asked = first["price_question"]
    assert (first["kind"], first["status"], first["by_itself"]) == ("price", "done", True)
    assert (asked["horizon"], asked["level_kind"]) == ("week", "last_close")
    assert asked["last_close_day"] == LAST_DAY.isoformat()
    alone = await show_run(client, await look(app))
    assert alone["event_id"] == first["event_id"]
    assert [agent["role"] for agent in alone["agents"]] == ["judge"]
    assert await look(app) is None
    assert len((await client.get("/api/price-questions")).json()) == 1
    diary = (await show(client, "price"))["diary"]
    assert [(entry["run_id"], entry["one_model"]) for entry in diary] == [
        (alone["id"], True),
        (first["id"], False),
    ]


async def test_a_weekly_forecast_is_scored(
    client: AsyncClient, app: FastAPI, weekend: Weekend, closes: FakeCloses
) -> None:
    await something_to_read(app, await add_microsoft(client))
    await switch(client, kind="price")
    run = await show_run(client, await look(app))
    question_id, asked = run["event_id"], run["price_question"]
    closes.put(date.fromisoformat(asked["day"]), "430")
    await let_the_day_end(app, question_id)
    await app.state.recorder.record(question_id)
    shown = (await client.get(f"/api/price-questions/{question_id}")).json()
    assert (shown["state"], shown["result"]["answer"]) == ("result_recorded", True)
    assert shown["forecast"]["call"] in ("right", "wrong", "no_call")


async def test_a_corrected_close_does_not_make_a_second_question_of_a_week(
    client: AsyncClient, app: FastAPI, weekend: Weekend, closes: FakeCloses
) -> None:
    await something_to_read(app, await add_microsoft(client))
    await switch(client, kind="price")
    assert await look(app)
    closes.put(LAST_DAY, "425")
    assert await look(app) is None


async def test_a_question_that_was_asked_by_hand_is_used(
    client: AsyncClient, app: FastAPI, weekend: Weekend
) -> None:
    company_id = await add_microsoft(client)
    await something_to_read(app, company_id)
    path = f"/api/companies/{company_id}/price-questions"
    asked = (await client.post(path, json={"horizon": "week"})).json()["id"]
    await switch(client, kind="price")
    assert (await show_run(client, await look(app)))["event_id"] == asked


async def test_one_model_reads_the_same_right_after_the_team(
    client: AsyncClient, app: FastAPI
) -> None:
    urgent = await add_report(client, app, "A", timedelta(hours=3))
    later = await add_report(client, app, "B", timedelta(hours=5))
    await switch(client, alone=True)
    started = [await show_run(client, await look(app)) for _ in range(4)]
    assert [run["event_id"] for run in started] == [urgent, urgent, later, later]
    assert [len(run["agents"]) for run in started] == [3, 1, 3, 1]
    assert started[1]["documents"] == started[0]["documents"]
    assert await look(app) is None


async def test_one_model_does_not_follow_a_team_that_failed(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    await add_report(client, app)
    fake.answer = lambda *_: "nonsense"
    await switch(client, alone=True)
    assert (await show_run(client, await look(app)))["status"] == "failed"
    assert await look(app) is None  # Neither one model nor the team once more.
    [entry] = (await show(client))["diary"]
    assert (entry["status"], entry["missed_because"]) == ("failed", None)


async def test_it_works_in_the_background_one_after_the_other(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    for ticker in "ABC":
        await add_report(client, app, ticker)
    await switch(client, alone=True)
    by_itself = app.state.forecasts_by_itself
    await by_itself.close()
    by_itself.check_every = 0.01
    by_itself.start()
    for _ in range(400):
        shown = await show(client)
        if len(shown["diary"]) == 6 and not shown["plan"]:
            break
        await asyncio.sleep(0.05)
    await by_itself.close()
    runs = sorted((await show(client))["diary"], key=lambda entry: entry["run_id"])
    spans = [await show_run(client, entry["run_id"]) for entry in runs]
    for before, after in pairwise(spans):
        assert before["finished_at"] <= after["started_at"]


# 2. Once


async def test_two_loops_at_once_start_one(
    client: AsyncClient,
    app: FastAPI,
    settings: Settings,
    fake: ScriptedFake,
    paid: Priced,
    closes: FakeCloses,
) -> None:
    for ticker in "AB":
        await add_report(client, app, ticker)
    await switch(client)
    fake.delay = 0.2
    other = make(settings, fake, paid, closes)
    both = [app.state.forecasts_by_itself, other.state.forecasts_by_itself]
    started = await asyncio.gather(*(one.look_around() for one in both for _ in range(3)))
    [run_id] = [number for number in started if number is not None]  # And not one of each report.
    await asyncio.gather(*(one.state.runner.wait(run_id) for one in (app, other)))
    assert len((await show(client))["diary"]) == 1
    assert (await show_run(client, run_id))["status"] == "done"


async def test_a_restart_in_between_starts_nothing_twice(
    settings: Settings, fake: ScriptedFake, paid: Priced, closes: FakeCloses
) -> None:
    fake.delay = 5
    app = make(settings, fake, paid, closes)
    async with app.router.lifespan_context(app), _client(app) as client:
        await add_report(client, app)
        await switch(client)
        assert await app.state.forecasts_by_itself.look_around()
    app = make(settings, fake, paid, closes)
    async with app.router.lifespan_context(app), _client(app) as client:
        assert await look(app) is None
        shown = await show(client)
        assert (shown["plan"], [entry["status"] for entry in shown["diary"]]) == ([], ["failed"])


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app), base_url="http://localhost")


async def test_nothing_starts_where_the_owner_was_faster(client: AsyncClient, app: FastAPI) -> None:
    event_id = await add_report(client, app)
    team = await add_lineup(client, *TEAM)
    body = {"lineup_id": team, "documents": [document()]}
    run_id = (await client.post(f"/api/events/{event_id}/runs", json=body)).json()["id"]
    await app.state.runner.wait(run_id)
    shown = await switch(client, alone=True)
    assert (shown["plan"], shown["diary"]) == ([], [])
    assert await look(app) is None
    # Another team by hand takes nothing from this one.
    other = await add_report(client, app, "B")
    body["lineup_id"] = await add_lineup(client, "bull", "judge")
    assert (await client.post(f"/api/events/{other}/runs", json=body)).status_code == 202
    assert (await show_run(client, await look(app)))["event_id"] == other


@pytest.mark.parametrize("how", ["failed", "cancelled"])
async def test_a_run_by_hand_without_a_forecast_is_in_the_diary(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake, how: str
) -> None:
    event_id = await add_report(client, app)
    team = (await switch(client, alone=True))["team"]["id"]
    body = {"lineup_id": team, "documents": [document()]}
    if how == "failed":
        fake.answer = lambda *_: "nonsense"
    else:
        fake.delay = 5
    run_id = (await client.post(f"/api/events/{event_id}/runs", json=body)).json()["id"]
    if how == "cancelled":
        shown = await show(client)
        assert (shown["plan"], shown["diary"]) == ([], [])  # It is still at work.
        await client.post(f"/api/runs/{run_id}/cancel")
    await app.state.runner.wait(run_id)
    fake.delay = 0
    assert await look(app) is None  # The owner has decided.
    shown = await show(client)
    [entry] = shown["diary"]
    assert (entry["run_id"], entry["status"], entry["by_hand"]) == (run_id, how, True)
    assert (entry["one_model"], entry["missed_because"]) == (False, None)
    assert entry["try_until"] is not None
    assert shown["plan"] == []
    # Later there is no time left, but it still says what has become of it.
    await on_for(app, timedelta(days=1))
    await move(app, event_id, timedelta(hours=1))
    [entry] = (await show(client))["diary"]
    assert (entry["run_id"], entry["try_until"]) == (run_id, None)
    # Once there is a forecast, there is nothing to say any more.
    await move(app, event_id, SOON)
    fake.answer = lambda *_: None
    run_id = (await client.post(f"/api/events/{event_id}/runs", json=body)).json()["id"]
    await app.state.runner.wait(run_id)
    assert (await show(client))["diary"] == []


async def test_a_failed_run_says_why_and_until_when_somebody_can_start_one(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    event_id = await add_report(client, app)
    fake.answer = lambda *_: "nonsense"
    team = (await switch(client))["team"]["id"]
    run = await show_run(client, await look(app))
    [entry] = (await show(client))["diary"]
    assert (entry["by_hand"], entry["text"]) == (False, run["error"])
    assert entry["text"]
    ends = datetime.fromisoformat(entry["try_until"])
    assert timedelta(hours=1, minutes=55) < ends - datetime.now(UTC) < timedelta(hours=2)
    fake.answer = lambda *_: None
    body = {"lineup_id": team, "documents": [document()]}
    by_hand = (await client.post(f"/api/events/{event_id}/runs", json=body)).json()["id"]
    await app.state.runner.wait(by_hand)
    [entry] = (await show(client))["diary"]
    assert (entry["run_id"], entry["try_until"]) == (run["id"], None)


async def test_a_start_by_hand_is_not_held_up(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    event_id = await add_report(client, app)
    await add_report(client, app, "B")
    await switch(client)
    fake.delay = 0.3
    first = await app.state.forecasts_by_itself.look_around()
    assert await app.state.forecasts_by_itself.look_around() is None  # One at a time.
    body = {"lineup_id": await add_lineup(client, "judge"), "documents": [document()]}
    assert (await client.post(f"/api/events/{event_id}/runs", json=body)).status_code == 202
    await app.state.runner.wait(first)
    assert await look(app)


async def test_another_team_takes_up_nothing_from_before(client: AsyncClient, app: FastAPI) -> None:
    await add_report(client, app, "A")
    before = (await switch(client))["since"]
    assert await look(app)
    ahead = await add_report(client, app, "B")
    changed = await switch(client, "bull", "judge")
    assert changed["since"] > before
    assert [planned["subject_id"] for planned in changed["plan"]] == [ahead]
    assert (await show_run(client, await look(app)))["event_id"] == ahead
    assert await look(app) is None
    # Off and on with the same team does not start anything again either.
    await switch(client, "bull", "judge", is_on=False)
    assert (await switch(client, "bull", "judge"))["plan"] == []
    assert len((await show(client))["diary"]) == 2


async def test_a_page_from_before_replaces_no_team(client: AsyncClient, app: FastAPI) -> None:
    old, new = await add_lineup(client, *TEAM), await add_lineup(client, "bull", "judge")
    assert (await show(client))["number"] is None
    pressed = await asyncio.gather(*(press(client, team, seen=None) for team in (old, new)))
    assert sorted(response.status_code for response in pressed) == [200, 409]
    seen = (await show(client))["number"]
    assert (await press(client, new)).status_code == 200

    refused = await press(client, old, seen=seen)
    assert (refused.status_code, refused.json()["code"]) == (409, "changed_elsewhere")
    shown = await show(client)
    assert (shown["is_on"], shown["team"]["id"]) == (True, new)
    assert shown["number"] != seen
    # Whoever wants to stop is never held up, and leaves the team as it was.
    stopped = await press(client, old, seen=seen, is_on=False)
    assert stopped.status_code == 200
    assert (stopped.json()["is_on"], stopped.json()["team"]["id"]) == (False, new)
    # The other switch is another one.
    assert (await press(client, old, kind="price", seen=None)).status_code == 200


async def test_a_page_from_before_the_update_can_still_switch_off(
    client: AsyncClient, app: FastAPI
) -> None:
    team = await add_lineup(client, *TEAM)
    assert (await press(client, team)).status_code == 200
    # Such a page does not know `seen` and leaves it out.
    body = {"team": team, "one_model": None}
    refused = await client.put("/api/by-itself/earnings", json={"is_on": True, **body})
    assert (refused.status_code, refused.json()["code"]) == (409, "changed_elsewhere")
    stopped = await client.put("/api/by-itself/earnings", json={"is_on": False, **body})
    assert (stopped.status_code, stopped.json()["is_on"]) == (200, False)


async def test_while_it_is_off_nothing_starts_and_nothing_counts_as_missed(
    client: AsyncClient, app: FastAPI
) -> None:
    event_id = await add_report(client, app)
    await switch(client)
    shown = await switch(client, is_on=False)
    assert (shown["is_on"], shown["since"], shown["plan"]) == (False, None, [])
    assert [agent["role"] for agent in shown["team"]["agents"]] == list(TEAM)
    assert await look(app) is None
    await move(app, event_id, timedelta(minutes=5))
    assert (await show(client))["diary"] == []


# 3. When


async def test_it_waits_for_its_window_and_not_beyond(client: AsyncClient, app: FastAPI) -> None:
    event_id = await add_report(client, app, ahead=timedelta(days=3))
    [planned] = (await switch(client))["plan"]
    report_at, opens, ends = (
        datetime.fromisoformat(planned[name]) for name in ("report_at", "opens_at", "ends_at")
    )
    assert report_at - ends == timedelta(hours=2)
    assert timedelta(hours=12) <= report_at - opens < timedelta(hours=36)
    assert await look(app) is None
    await on_for(app, timedelta(days=1))
    await move(app, event_id, timedelta(hours=1, minutes=59))
    app.state.forecasts_by_itself._last_look = None  # The app was off meanwhile.
    assert await look(app) is None
    shown = await show(client)
    assert shown["plan"] == []
    [entry] = shown["diary"]
    assert (entry["missed_because"], entry["run_id"]) == ("not_running", None)
    assert entry["subject_id"] == event_id


async def test_a_moved_report_gets_a_new_window(client: AsyncClient, app: FastAPI) -> None:
    event_id = await add_report(client, app, ahead=timedelta(days=3))
    await switch(client)
    await on_for(app, timedelta(days=1))
    assert await look(app) is None
    # Brought forward too far. The app was on, so that is not the reason.
    await move(app, event_id, timedelta(hours=1))
    assert await look(app) is None
    [entry] = (await show(client))["diary"]
    assert entry["missed_because"] == "moved"
    # And back again: now there is time, and that it was moved is no reason any more.
    await move(app, event_id, SOON)
    [planned] = (await show(client))["plan"]
    assert planned["in_the_way"] is None
    assert await look(app)
    [entry] = (await show(client))["diary"]
    assert (entry["status"], entry["missed_because"]) == ("done", None)
    # Once more moved, it still has its forecast.
    await move(app, event_id, timedelta(hours=6))
    assert await look(app) is None


async def test_a_report_that_came_in_too_late_says_so(client: AsyncClient, app: FastAPI) -> None:
    await switch(client)
    await on_for(app, timedelta(days=1))
    assert await look(app) is None
    await add_report(client, app, ahead=timedelta(hours=1))
    assert await look(app) is None
    [entry] = (await show(client))["diary"]
    assert entry["missed_because"] == "added_late"


async def test_a_missed_week_is_in_the_diary(
    client: AsyncClient, app: FastAPI, weekend: Weekend
) -> None:
    await something_to_read(app, await add_microsoft(client))
    await switch(client, kind="price")
    await on_for(app, timedelta(days=1))
    now = datetime.now(UTC)
    weekend.window = replace(weekend.window, ends=now)
    assert await look(app) is None
    [entry] = (await show(client, "price"))["diary"]
    assert (entry["missed_because"], entry["subject_id"]) == ("not_running", None)


async def test_it_waits_for_the_news_of_the_day_but_not_for_ever(
    client: AsyncClient, app: FastAPI, weekend: Weekend, closes: FakeCloses
) -> None:
    class News:
        name, countries = "made-up-news", frozenset(Country)

    app.state.forecasts_by_itself._news = [News()]
    await something_to_read(app, await add_microsoft(client))
    await switch(client, kind="price")
    now = datetime.now(UTC)
    first_half = Window(now - timedelta(hours=1), now + timedelta(hours=2), now.date())
    weekend.window = first_half
    assert await look(app) is None
    assert await in_the_way(client, "price") is None  # Nothing is wrong yet.
    collected = "INSERT INTO collected_days VALUES ('made-up-news', 1, :day)"
    await execute(app, collected, day=now.date() - timedelta(days=1))
    assert await look(app) is None
    await execute(app, collected, day=now.date())
    # The close of the week as well.
    older = EXCHANGES[Country.US].sessions(LAST_DAY - timedelta(days=9), LAST_DAY)[-2]
    closes.prices.clear()
    closes.put(older, "410")
    assert await look(app) is None
    assert await in_the_way(client, "price") is None
    # In the second half it does without the news, but never without the close of the week.
    weekend.window = replace(first_half, opens=now - timedelta(hours=3))
    await execute(app, "DELETE FROM collected_days")
    assert await look(app) is None
    assert await in_the_way(client, "price") == "no_close"
    assert (await client.get("/api/price-questions")).json() == []
    closes.put(LAST_DAY, "420")
    run = await show_run(client, await look(app))
    assert run["price_question"]["last_close_day"] == LAST_DAY.isoformat()


async def test_a_week_without_its_close_is_missed(
    client: AsyncClient, app: FastAPI, weekend: Weekend, closes: FakeCloses
) -> None:
    await something_to_read(app, await add_microsoft(client))
    await switch(client, kind="price")
    older = EXCHANGES[Country.US].sessions(LAST_DAY - timedelta(days=9), LAST_DAY)[-2]
    closes.prices.clear()
    closes.put(older, "410")
    assert await look(app) is None
    await on_for(app, timedelta(days=1))
    weekend.window = replace(weekend.window, ends=datetime.now(UTC))
    [entry] = (await show(client, "price"))["diary"]
    assert (entry["missed_because"], entry["run_id"]) == ("no_close", None)


# 4. What is in the way


async def test_no_estimate_waits_for_one(client: AsyncClient, app: FastAPI) -> None:
    event_id = await add_report(client, app, eps_estimate=None)
    await switch(client)
    assert await look(app) is None
    assert await in_the_way(client) == "no_estimate"
    await client.patch(f"/api/events/{event_id}", json={"eps_estimate": "1.2"})
    assert await look(app)


async def test_nothing_to_read_is_missed_with_that_reason(
    client: AsyncClient, app: FastAPI
) -> None:
    event_id = await add_event(client, report_at=(datetime.now(UTC) + SOON).isoformat())
    await switch(client)
    for _ in range(3):
        assert await look(app) is None
    assert await in_the_way(client) == "nothing_to_read"
    async with app.state.sessions() as session:  # Not a row for each look.
        assert await session.scalar(text("SELECT count(*) FROM start_notes")) == 1
    await on_for(app, timedelta(days=1))
    await move(app, event_id, timedelta(hours=1))
    [entry] = (await show(client))["diary"]
    assert entry["missed_because"] == "nothing_to_read"
    assert "No stored document" in entry["text"]


async def test_a_share_price_needs_no_news_but_a_report_does(
    client: AsyncClient, app: FastAPI, weekend: Weekend
) -> None:
    company_id = await add_microsoft(client)
    await switch(client, kind="price")
    assert await look(app) is None
    assert await in_the_way(client, "price") == "nothing_to_read"  # No past prices either.
    past = every_day_one_percent(LAST_DAY, 420)
    await store(app, {day: (close, close) for day, close in past.items()}, company_id=company_id)
    run = await show_run(client, await look(app))
    assert run["status"] == "done"
    [paper] = run["documents"]
    assert paper["title"].startswith("Closing prices of Microsoft until")
    [entry] = (await show(client, "price"))["diary"]
    assert (entry["run_id"], entry["missed_because"]) == (run["id"], None)

    report_at = (datetime.now(UTC) + SOON).isoformat()
    report = {"period": "2027-Q1", "report_at": report_at, "eps_estimate": "1.2"}
    report |= {"eps_basis": "gaap", "currency": "USD"}
    added = await client.post(f"/api/companies/{company_id}/events", json=report)
    assert added.status_code == 201, added.text
    await switch(client)
    assert await look(app) is None
    assert await in_the_way(client) == "nothing_to_read"


async def test_one_with_a_problem_does_not_hold_up_the_next(
    client: AsyncClient, app: FastAPI
) -> None:
    await add_report(client, app, "A", timedelta(hours=3), eps_estimate=None)
    fine = await add_report(client, app, "B")
    await switch(client)
    assert (await show_run(client, await look(app)))["event_id"] == fine


async def test_a_report_that_is_out_already_gets_none(client: AsyncClient, app: FastAPI) -> None:
    await add_report(client, app)
    await switch(client)
    day = datetime.now(UTC).date()
    await execute(
        app,
        "INSERT INTO estimate_snapshots (company_id, source, period, report_date, day, number, "
        "taken_at, eps_actual) VALUES (1, 'finnhub-earnings', '2027-Q1', :day, :day, 1, now(), 2)",
        day=day - timedelta(days=1),
    )
    assert await look(app) is None
    assert await in_the_way(client) == "reported"


async def test_a_fault_is_written_down_and_does_not_hold_up_the_next(
    client: AsyncClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = await add_report(client, app, "A", timedelta(hours=3))
    fine = await add_report(client, app, "B")
    await switch(client)
    start = loop.start_on_report

    async def fail_once(session: Any, event_id: int, *rest: Any) -> int:
        if event_id == broken:
            raise RuntimeError("Never shown")
        return await start(session, event_id, *rest)

    monkeypatch.setattr(loop, "start_on_report", fail_once)
    assert (await show_run(client, await look(app)))["event_id"] == fine
    [planned] = (await show(client))["plan"]
    assert planned["in_the_way"]["reason"] == "other"
    assert "Never shown" not in planned["in_the_way"]["text"]


async def test_a_fault_while_it_is_noted_does_not_hold_up_the_next(
    client: AsyncClient, app: FastAPI, paid: Priced, monkeypatch: pytest.MonkeyPatch
) -> None:
    await set_budget(client)
    await add_report(client, app, "A", timedelta(hours=3))
    await switch(client, model=PAID, alone=True)
    paid.highest = Decimal("0.20")
    foresee = loop.foresee

    async def fail(*_: Any) -> None:
        raise RuntimeError("Never shown")

    # Without the amount for both, it asks for that of this one.
    monkeypatch.setattr(loop, "foresee", fail)
    assert await look(app) is None
    [planned] = (await show(client))["plan"]
    assert Decimal(planned["in_the_way"]["agree_usd"]) == Decimal("0.60")

    monkeypatch.setattr(loop, "foresee", foresee)
    await add_report(client, app, "B", timedelta(hours=2, minutes=30), eps_estimate=None)
    fine = await add_report(client, app, "C")
    paid.highest = Decimal("0.10")
    monkeypatch.setattr(loop, "StartNote", fail)
    assert (await show_run(client, await look(app)))["event_id"] != fine  # A, and B had a fault.
    assert await look(app)


async def test_a_fault_while_it_checks_one_does_not_hold_up_the_next(
    client: AsyncClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = await add_report(client, app, "A", timedelta(hours=3))
    fine = await add_report(client, app, "B")
    await switch(client)
    by_itself = app.state.forecasts_by_itself
    has_settled = by_itself._has_settled

    async def fail_once(session: Any, start: Any, now: datetime) -> bool:
        if start.slot.event.id == broken:
            raise RuntimeError("Never shown")
        return bool(await has_settled(session, start, now))

    monkeypatch.setattr(by_itself, "_has_settled", fail_once)
    assert (await show_run(client, await look(app)))["event_id"] == fine


async def test_a_run_that_nobody_works_on_does_not_block_the_others(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake, monkeypatch: pytest.MonkeyPatch
) -> None:
    await add_report(client, app, "A", timedelta(hours=3))
    await add_report(client, app, "B")
    await switch(client)
    fake.delay = 5
    first = await app.state.forecasts_by_itself.look_around()
    async with asyncio.timeout(5):
        while not fake.active:  # noqa: ASYNC110
            await asyncio.sleep(0.01)
    task = app.state.runner._tasks.pop(first)  # As if it had been lost.
    for step in (
        "ALTER TABLE runs DISABLE TRIGGER USER",
        "UPDATE runs SET started_at = started_at - interval '1 hour'",
        "ALTER TABLE runs ENABLE TRIGGER USER",
    ):
        await execute(app, step)
    # It has just called a model, so it can be at work in another loop, however long ago it began.
    assert await look(app) is None
    assert (await show_run(client, first))["status"] == "running"
    monkeypatch.setattr(loop, "LEFT_BEHIND", timedelta(0))
    fake.delay = 0
    second = await look(app)
    assert second not in (None, first)
    lost = await show_run(client, first)
    assert (lost["status"], lost["error"]) == ("failed", "The service stopped during this run")
    task.cancel()
    await asyncio.wait([task])


async def test_an_estimate_that_changes_during_the_start_waits_for_the_next_look(
    client: AsyncClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    event_id = await add_report(client, app)
    await switch(client)
    wait_for_turn = loop.wait_for_turn

    async def change_first(session: Any) -> None:
        await execute(
            app, "UPDATE earnings_events SET eps_estimate = 9 WHERE id = :id", id=event_id
        )
        await wait_for_turn(session)

    monkeypatch.setattr(loop, "wait_for_turn", change_first)
    assert await look(app) is None  # The run would not know the new one.
    assert await look(app)
    async with app.state.sessions() as session:
        assert await session.scalar(text("SELECT eps_estimate FROM runs")) == 9


async def test_news_are_collected_for_companies_that_will_be_asked_about(
    client: AsyncClient, app: FastAPI
) -> None:
    """Some sources skip a company without a report ahead. It would then have nothing to read."""

    class News:
        name, countries, without_event = "made-up-news", frozenset(Country), False

    company_id = await add_microsoft(client)
    collector = app.state.collector
    assert await collector._missing_today(News()) == []
    await switch(client, kind="price")
    assert [company.id for company in await collector._missing_today(News())] == [company_id]
    await switch(client, kind="price", is_on=False)
    assert await collector._missing_today(News()) == []


async def test_no_price_is_missed_with_that_reason(
    client: AsyncClient, app: FastAPI, weekend: Weekend, closes: FakeCloses
) -> None:
    await something_to_read(app, await add_microsoft(client))
    await switch(client, kind="price")
    closes.prices.clear()
    assert await look(app) is None
    assert await in_the_way(client, "price") == "no_close"
    assert (await client.get("/api/price-questions")).json() == []


# 5. Money


async def test_the_cost_is_there_before_it_is_switched_on(
    client: AsyncClient, app: FastAPI
) -> None:
    await set_budget(client)
    for ticker, ahead in (("A", SOON), ("B", timedelta(days=5)), ("C", timedelta(days=20))):
        await add_report(client, app, ticker, ahead)
    team = await add_lineup(client, *TEAM, model=PAID)
    alone = await add_lineup(client, "judge", model=PAID)
    shown = await cost(client, team, alone)
    figures = {name: Decimal(value) for name, value in shown.items() if name.endswith("usd")}
    assert figures == {
        "usual_usd": Decimal("0.15"),
        "one_model_usual_usd": Decimal("0.05"),
        "at_most_usd": Decimal("0.30"),
        "week_usual_usd": Decimal("0.40"),  # Two reports, with the team and one model each.
        "week_at_most_usd": Decimal("1.00"),  # One model can answer twice.
    }
    assert (shown["expected"], shown["due_now"], shown["refusal"]) == (2, True, None)
    assert (await cost(client, await add_lineup(client, *TEAM)))["at_most_usd"] == "0"


async def test_the_week_can_cost_what_was_agreed_while_it_is_on(
    client: AsyncClient, app: FastAPI
) -> None:
    await set_budget(client)
    await add_report(client, app)
    team = await add_lineup(client, *TEAM, model=PAID)
    alone = await add_lineup(client, "judge", model=PAID)

    async def week(one_model: int | None = alone) -> Decimal:
        return Decimal((await cost(client, team, one_model))["week_at_most_usd"])

    assert await week() == Decimal("0.50")  # 0.30, and two answers for 0.10 each.
    assert (await press(client, team, alone, at_most_usd="0.70")).status_code == 200
    assert await week() == Decimal("0.90")
    assert await week(None) == Decimal("0.30")  # Not what is switched on.
    assert (await press(client, team, alone, is_on=False)).status_code == 200
    assert await week() == Decimal("0.50")
    # And that is what they get.
    assert (await press(client, team, alone, at_most_usd="0.70")).status_code == 200
    budgets = [(await show_run(client, await look(app)))["budget_usd"] for _ in range(2)]
    assert sum(map(Decimal, budgets)) == Decimal("0.90")


async def test_a_team_that_costs_money_needs_an_amount(client: AsyncClient, app: FastAPI) -> None:
    team = await add_lineup(client, *TEAM, model=PAID)
    assert (await cost(client, team))["refusal"]["code"] == "no_budget"
    refused = await press(client, team)
    assert refused.status_code == 409
    assert "no monthly budget" in refused.json()["detail"]
    await set_budget(client)
    assert (await press(client, team, at_most_usd=None)).status_code == 422
    refused = await press(client, team, at_most_usd="0.29")
    assert refused.status_code == 409
    assert "can now cost up to $0.30, and not $0.29" in refused.json()["detail"]
    assert (await show(client))["is_on"] is False
    shown = (await press(client, team)).json()
    assert (shown["is_on"], Decimal(shown["at_most_usd"])) == (True, Decimal("0.30"))


async def test_no_run_can_cost_more_than_was_agreed(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    await set_budget(client)
    await add_report(client, app)
    await switch(client, model=PAID)
    # A provider that charges more than its list says. The run stops at the amount.
    paid.cost = Decimal("0.20")
    run = await show_run(client, await look(app))
    assert Decimal(run["budget_usd"]) == Decimal("0.30")
    assert run["status"] == "failed"


async def test_one_model_alone_takes_no_more_from_the_month_than_it_can_cost(
    client: AsyncClient, app: FastAPI
) -> None:
    await set_budget(client)
    await add_report(client, app)
    await switch(client, model=PAID, alone=True)
    budgets = [(await show_run(client, await look(app)))["budget_usd"] for _ in range(2)]
    assert [Decimal(budget) for budget in budgets] == [Decimal("0.30"), Decimal("0.20")]


async def test_one_model_alone_can_answer_a_second_time(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    await set_budget(client)
    await add_report(client, app)
    await switch(client, model=PAID, alone=True)
    assert await look(app)
    first = len(paid.prompts) + 1
    paid.answer = lambda prompt, number: "no" if len(paid.prompts) == first else None
    alone = await show_run(client, await look(app))
    assert (alone["status"], Decimal(alone["spent_usd"])) == ("done", Decimal("0.10"))


async def test_a_dearer_run_waits_for_a_new_yes(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    await set_budget(client)
    await add_report(client, app)
    since = (await switch(client, model=PAID, alone=True))["since"]
    paid.highest = Decimal("0.20")
    assert await look(app) is None
    [planned] = (await show(client))["plan"]
    waiting = planned["in_the_way"]
    assert (waiting["reason"], Decimal(waiting["agree_usd"])) == ("dearer", Decimal("0.60"))
    assert paid.prompts == []

    # The new amount is for the same team, so its time goes on.
    agreed = await switch(client, model=PAID, alone=True, at_most_usd=waiting["agree_usd"])
    assert agreed["since"] == since
    assert agreed["plan"][0]["in_the_way"] is None
    assert Decimal((await show_run(client, await look(app)))["budget_usd"]) == Decimal("0.60")


async def test_a_full_budget_is_waited_for(client: AsyncClient, app: FastAPI, paid: Priced) -> None:
    await set_budget(client, "0.20")
    await add_report(client, app)
    await switch(client, model=PAID)
    assert await look(app) is None
    assert await in_the_way(client) == "budget_too_low"
    await set_budget(client)
    assert await look(app)


async def test_a_missing_key_and_an_unknown_price_are_waited_for(
    client: AsyncClient,
    app: FastAPI,
    settings: Settings,
    fake: ScriptedFake,
    paid: Priced,
) -> None:
    await set_budget(client)
    await add_report(client, app)
    await switch(client, model=PAID)
    paid.trouble = ProviderError("the price list is away", cost_usd=Decimal(0), retry=True)
    assert await look(app) is None
    assert await in_the_way(client) == "no_price"
    without = create_app(settings, {"fake": fake})
    assert await without.state.forecasts_by_itself.look_around() is None
    assert await in_the_way(client) == "no_key"
    paid.trouble = None
    assert await look(app)


async def test_what_cannot_be_switched_on(client: AsyncClient, app: FastAPI) -> None:
    await set_budget(client)
    team, alone = await add_lineup(client, *TEAM), await add_lineup(client, "judge")
    real = await add_lineup(client, "judge", model=PAID)
    other = await add_lineup(client, "judge", model="anthropic:some-model")
    path = "/api/by-itself/earnings"
    for status, body in (
        (404, {"team": 99}),
        (404, {"team": team, "one_model": 99}),
        (422, {"team": team, "one_model": team}),
        (422, {"team": alone, "one_model": alone}),
        (422, {"team": team, "one_model": real}),
        (409, {"team": other, "at_most_usd": "5"}),
    ):
        response = await client.put(path, json={"is_on": True, "seen": None, **body})
        assert response.status_code == status, response.text
    assert (await cost(client, other))["refusal"]["code"] == "no_key"
    assert (await show(client))["is_on"] is False


# 6. A team with an instruction of the owner (045)


WORDS = "Say which one-off effects could move the result."


async def test_the_instruction_is_part_of_the_agreed_cost(
    client: AsyncClient, app: FastAPI, paid: Priced, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Less to read than usual, so that a cent shows the difference.
    monkeypatch.setattr(loop, "ASSUMED", replace(loop.ASSUMED, sizes=[DocumentSize(2_000)]))
    await set_budget(client)
    await add_report(client, app)
    for roles in (("judge", "judge"), ("judge",)):  # One is a team as well.
        paid.per_token = Decimal(0)
        plain = await add_lineup(client, *roles, model=PAID)
        told = await instruct(app, plain, "judge", WORDS)
        paid.per_token = Decimal("0.00003")
        shown = [Decimal((await cost(client, one))["at_most_usd"]) for one in (plain, told)]
        assert shown[1] > shown[0], roles
        refused = await press(client, told, at_most_usd=str(shown[0]))
        assert refused.status_code == 409
        assert (await press(client, told)).status_code == 200
    run = await show_run(client, await look(app))
    assert (run["lineup_id"], run["status"]) == (told, "done")
    assert Decimal(run["budget_usd"]) == shown[1]
    assert run["made_from"]["instructions"] == [{"agent": "judge", "text": WORDS}]
    assert all(WORDS in prompt.system for prompt in paid.prompts)


async def test_a_told_judge_is_a_team_and_never_one_model_alone(
    client: AsyncClient, app: FastAPI
) -> None:
    event_id = await add_report(client, app)
    plain = await add_lineup(client, "judge")
    told = await instruct(app, plain, "judge", WORDS)
    team = await add_lineup(client, *TEAM)
    path = "/api/by-itself/earnings"
    for number in (team, plain, told):
        body = {"is_on": True, "team": number, "one_model": told, "seen": None}
        response = await client.put(path, json=body)
        assert (response.status_code, "has no instruction" in response.text) == (422, True)
        asked = {"team": number, "one_model": told}
        assert (await client.get(f"{path}/cost", params=asked)).status_code == 422
    forced = (
        "INSERT INTO forecast_switches (kind, is_on, lineup_id, alone_id) "
        "VALUES ('earnings', true, :team, :alone)"
    )
    assert await refused(app, forced, team=team, alone=told) == TOLD_ALONE
    async with app.state.sessions() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        with pytest.raises(DBAPIError) as caught:
            await session.execute(text(forced), {"team": team, "alone": told})
        assert error_code(caught.value) == TOLD_ALONE

    shown = (await press(client, told, plain)).json()
    assert shown["team"]["made_from"]["instructions"] == [{"agent": "judge", "text": WORDS}]
    assert (shown["one_model"]["id"], shown["one_model"]["made_from"]) == (plain, None)
    first, second = [await show_run(client, await look(app)) for _ in range(2)]
    assert (first["lineup_id"], second["lineup_id"]) == (told, plain)
    diary = (await show(client))["diary"]
    named = [(one["lineup_id"], one["one_model"]) for one in diary]
    assert named == [(plain, True), (told, False)]

    said = (await client.get(f"/api/events/{event_id}/who-says-what")).json()[0]
    assert (said["agents"]["run_id"], said["one_model"]["run_id"]) == (first["id"], second["id"])
    # The Lab counts the first as a team, and both for the test of the idea.
    await report_is_out(app, event_id)
    await add_result(client, event_id, EPS_RESULT)
    params = {"question": "eps_beat", "version": first["version"]}
    beside = (await client.get("/api/lab/beside", params=params)).json()
    assert beside["version"]["one_model"] is None
    assert [one["other"]["lineup_id"] for one in beside["beside"] if one["other"]] == [plain]
    params = {"question": "eps_beat"}
    [test] = (await client.get("/api/lab/tests", params=params)).json()["tests"]
    assert (test["lineup_id"], test["comparison"]["shared_events"]) == (told, 1)
    assert test["left_out"] == []


async def test_the_other_team_can_be_asked_after_a_run_by_itself(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    await set_budget(client)
    event_id = await add_report(client, app)
    plain = await add_lineup(client, *TEAM, model=PAID)
    told = await instruct(app, plain, "judge", WORDS)
    paid.per_token = Decimal("0.000003")
    assert (await press(client, told)).status_code == 200
    first = await look(app)
    offers = "/api/runs/{}/other-versions"
    [offer] = (await client.get(offers.format(first))).json()
    assert (offer["lineup_id"], offer["can_start"]) == (plain, True)
    body = {"lineup_id": plain, "documents_of_run": first}
    started = await client.post(f"/api/events/{event_id}/runs", json=body)
    assert started.status_code == 202, started.text
    await asyncio.wait_for(app.state.runner.wait(started.json()["id"]), 20)
    [back] = (await client.get(offers.format(started.json()["id"]))).json()
    assert (back["lineup_id"], back["run_id"]) == (told, first)
    # The same documents, so the difference is the instruction.
    prices = [Decimal(one["estimate"]["at_most_usd"]) for one in (offer, back)]
    assert prices[1] > prices[0]


# 7. What the database makes sure of


BY_ITSELF = (
    "INSERT INTO runs (event_id, lineup_id, status, budget_usd, eps_basis, currency, started_at, "
    "by_itself) VALUES (:event, :lineup, :status, :budget, 'ifrs', 'EUR', now(), true)"
)


async def refused(app: FastAPI, statement: str, **values: Any) -> str | None:
    with pytest.raises(DBAPIError) as caught:
        await execute(app, statement, **values)
    return error_code(caught.value)


async def test_the_database_only_lets_start_what_is_switched_on(
    client: AsyncClient, app: FastAPI
) -> None:
    await set_budget(client)
    event, other = await add_event(client), await add_event(client, "B")
    team = await add_lineup(client, *TEAM, model=PAID)
    run = {"event": event, "lineup": team, "status": "done", "budget": Decimal("0.30")}
    assert await refused(app, BY_ITSELF, **run) == NOT_SWITCHED_ON
    await switch(client, model=PAID)
    another = await add_lineup(client, "judge", model=PAID)
    assert await refused(app, BY_ITSELF, **{**run, "lineup": another}) == NOT_SWITCHED_ON
    assert await refused(app, BY_ITSELF, **{**run, "budget": Decimal("0.31")}) == NOT_SWITCHED_ON
    await execute(app, BY_ITSELF, **run)
    assert await refused(app, BY_ITSELF, **run) == "23505"  # Once for each report and team.
    await execute(app, BY_ITSELF, **{**run, "event": other, "status": "running"})
    third = await add_event(client, "C")
    # One at a time.
    assert await refused(app, BY_ITSELF, **{**run, "event": third, "status": "running"}) == "23505"
    await switch(client, model=PAID, is_on=False, at_most_usd=None)
    assert await refused(app, BY_ITSELF, **{**run, "event": third}) == NOT_SWITCHED_ON


async def test_the_switch_and_the_notes_never_change(client: AsyncClient, app: FastAPI) -> None:
    await add_event(client, report_at=(datetime.now(UTC) + SOON).isoformat())
    await switch(client)
    await look(app)
    paid = await add_lineup(client, "judge", model=PAID)
    without = "INSERT INTO forecast_switches (kind, is_on, lineup_id) VALUES ('price', true, :id)"
    assert await refused(app, without, id=paid) == NO_AMOUNT
    for statement in (
        "UPDATE forecast_switches SET at_most_usd = 9",
        "DELETE FROM forecast_switches",
        "TRUNCATE forecast_switches",
        "UPDATE start_notes SET reason = 'no_key'",
        "DELETE FROM start_notes",
        "TRUNCATE start_notes",
        "UPDATE runs SET by_itself = NOT by_itself",
    ):
        if statement.startswith("UPDATE runs"):
            await add_report(client, app, "B")
            assert await look(app)
        assert await refused(app, statement) == ROW_NEVER_CHANGES, statement
