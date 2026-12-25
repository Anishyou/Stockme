"""Looking back by itself: on which results, once each, and never without the switch."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text

from stockme.config import Settings
from stockme.db import SessionFactory
from stockme.looking_back.candidates import company_and_end
from stockme.main import create_app
from stockme.models import Company, Country, Question
from stockme.sources import Collector, Http
from stockme.sources.base import Source
from tests.helpers import (
    CORRECTION,
    EPS_RESULT,
    INDEX_RESULT,
    ScriptedFake,
    add_event,
    add_result,
    report_is_out,
    start_run,
)
from tests.look_back_helpers import (
    FAKE,
    PAID,
    Priced,
    answering,
    dump,
    end,
    explained,
    is_look_back,
    look_around,
    look_back,
    looks,
    press,
    scored,
    switch,
)
from tests.price_helpers import (
    LAST_DAY,
    FakeCloses,
    add_microsoft,
    ask_price,
    forecast_price,
    let_the_day_end,
    move_lock,
)

NO = 0.3
SETTLED = 4  # So many days after the report, all news of the day after are there.


@pytest.fixture
def paid() -> Priced:
    provider = Priced()
    provider.answer = answering(NO, explained())
    return provider


@pytest.fixture
def closes() -> FakeCloses:
    closes = FakeCloses()
    closes.put(LAST_DAY, "420")
    return closes


@pytest.fixture
async def app(
    settings: Settings, fake: ScriptedFake, paid: Priced, closes: FakeCloses
) -> AsyncIterator[FastAPI]:
    fake.answer = answering(NO, explained())
    app = create_app(settings, {"fake": fake, "openrouter": paid}, closes=closes)
    async with app.router.lifespan_context(app):
        app.state.look_backs.tools = replace(app.state.look_backs.tools, pauses=(0.0, 0.0))
        yield app


async def state(client: AsyncClient) -> dict[str, Any]:
    shown: dict[str, Any] = (await client.get("/api/looking-back/switch")).json()
    return shown


async def test_it_is_off_until_it_is_switched_on_and_covers_no_earlier_result(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    assert await state(client) == {"is_on": False, "model": None, "since": None, "problem": None}
    before = await scored(client, app, days_ago=SETTLED)
    assert await look_around(app) == []
    shown = await switch(client)
    assert (shown["is_on"], shown["model"]) == (True, FAKE)
    assert await look_around(app) == []

    run = await scored(client, app, ticker="B", days_ago=SETTLED)
    locked = await dump(app)
    [number] = await look_around(app)
    assert await dump(app) == locked
    newest = (await looks(client, run))["newest"]
    assert (newest["id"], newest["by_itself"], newest["day_was_over"]) == (number, True, True)
    assert (await looks(client, before))["newest"] is None
    # Once for each result.
    assert await look_around(app) == []

    await switch(client, is_on=False)
    missed = await scored(client, app, ticker="C", days_ago=SETTLED)
    assert await look_around(app) == []
    # Switched on again, it starts from there. What came in between stays without.
    await switch(client)
    assert await look_around(app) == []
    assert (await looks(client, missed))["newest"] is None


async def test_another_model_leaves_nothing_out(client: AsyncClient, app: FastAPI) -> None:
    since = (await switch(client))["since"]
    run = await scored(client, app, days_ago=SETTLED)
    assert (await switch(client, "fake:other"))["since"] == since
    assert len(await look_around(app)) == 1
    assert (await looks(client, run))["newest"]["model"] == "fake:other"


async def test_it_works_in_the_background(client: AsyncClient, app: FastAPI) -> None:
    loop = app.state.look_backs_by_itself
    await loop.close()
    await switch(client)
    run = await scored(client, app, days_ago=SETTLED)
    loop.check_every = 0.05
    loop.start()
    async with asyncio.timeout(10):
        while (await looks(client, run))["newest"] is None:  # noqa: ASYNC110  (as elsewhere)
            await asyncio.sleep(0.05)


async def test_a_failed_one_is_not_tried_again(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    await switch(client)
    run = await scored(client, app, days_ago=SETTLED)
    fake.answer = answering(NO, "I would rather not.")
    assert len(await look_around(app)) == 1
    asked = len(fake.prompts)
    fake.answer = answering(NO, explained())
    assert await look_around(app) == []
    assert len(fake.prompts) == asked
    assert (await looks(client, run))["failed"]["by_itself"] is True
    # The owner still can.
    assert (await look_back(client, app, run))["newest"]["by_itself"] is False


async def test_a_correction_is_a_new_result(client: AsyncClient, app: FastAPI) -> None:
    await switch(client)
    run = await scored(client, app, days_ago=SETTLED)
    [first] = await look_around(app)
    await add_result(client, run["event_id"], {**EPS_RESULT, "reported_eps": "2", **CORRECTION})
    [second] = await look_around(app)
    after = await looks(client, run)
    assert (after["newest"]["id"], [one["id"] for one in after["earlier"]]) == (second, [first])
    assert await look_around(app) == []


async def test_ten_teams_do_not_cost_ten_look_backs(client: AsyncClient, app: FastAPI) -> None:
    """Only the first team of agents. One model alone is no team, whenever it locked."""
    await switch(client)
    event_id = await add_event(client)
    runs = []
    for roles in (["judge"], ["news", "judge"], ["filings", "judge"], ["news", "judge"]):
        run = await start_run(client, event_id, *roles)
        await app.state.runner.wait(run["id"])
        await move_lock(app, run["id"], datetime.now(UTC) - timedelta(days=9 - len(runs)))
        runs.append(run)
    await report_is_out(app, event_id, timedelta(days=SETTLED))
    await add_result(client, event_id, EPS_RESULT)
    await add_result(client, event_id, INDEX_RESULT)
    assert len(await look_around(app)) == 2  # One for each question.
    for question in ("eps_beat", "beats_index"):
        found = [(await looks(client, run, question))["newest"] is not None for run in runs]
        assert found == [False, True, False, False]


async def test_it_waits_for_the_news_of_the_day_after(client: AsyncClient, app: FastAPI) -> None:
    await switch(client)
    run = await scored(client, app)
    assert await look_around(app) == []
    assert (await state(client))["problem"] is None
    await move_lock(app, run["id"], datetime.now(UTC) - timedelta(days=9))
    await report_is_out(app, run["event_id"], timedelta(days=SETTLED))
    assert len(await look_around(app)) == 1


async def test_what_the_owner_looked_back_on_needs_no_other(
    client: AsyncClient, app: FastAPI
) -> None:
    await switch(client)
    run = await scored(client, app, days_ago=SETTLED)
    await look_back(client, app, run)
    assert await look_around(app) == []


async def test_a_button_while_the_loop_starts(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    await switch(client)
    run = await scored(client, app, days_ago=SETTLED)
    fake.delay = 0.2
    loop = app.state.look_backs_by_itself
    pressed, *found = await asyncio.gather(
        press(client, run), loop.look_around(), loop.look_around(), loop.look_around()
    )
    started = [number for numbers in found for number in numbers]
    if pressed.status_code == 202:
        started.append(pressed.json()["id"])
    # The button after the loop is a second one only if the first has ended. Here it has not.
    assert len(started) == 1
    await end(app, started[0])
    async with app.state.sessions() as session:
        assert await session.scalar(text("SELECT count(*) FROM look_backs")) == 1


async def test_money_is_not_for_made_up_forecasts_and_no_made_up_reason_for_real_ones(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    await client.put("/api/budget", json={"limit_usd": "50"})
    await switch(client, PAID)
    await scored(client, app, days_ago=SETTLED)
    assert await look_around(app) == []
    await switch(client, FAKE)
    real = await scored(client, app, ticker="B", model=PAID, days_ago=SETTLED)
    assert len(await look_around(app)) == 1  # Of the fake one.
    assert (await looks(client, real))["newest"] is None
    await switch(client, PAID)
    assert len(await look_around(app)) == 1
    assert (await looks(client, real))["newest"]["made_up"] is False
    assert sum(map(is_look_back, paid.prompts)) == 1


async def test_a_paid_model_needs_a_monthly_budget_and_waits_until_it_fits(
    client: AsyncClient, app: FastAPI, paid: Priced
) -> None:
    body = {"is_on": True, "model": PAID}
    refused = await client.put("/api/looking-back/switch", json=body)
    assert (refused.status_code, "no monthly budget" in refused.json()["detail"]) == (409, True)
    no_key = {"is_on": True, "model": "anthropic:claude-opus-5-6"}
    refused = await client.put("/api/looking-back/switch", json=no_key)
    assert refused.json()["detail"] == "No API key is set for: anthropic"
    assert (await state(client))["is_on"] is False

    await client.put("/api/budget", json={"limit_usd": "2.10"})
    await switch(client, PAID)
    paid.cost = paid.highest
    await scored(client, app, model=PAID, days_ago=SETTLED)
    await client.put("/api/budget", json={"limit_usd": "1.20"})  # The run took 1.00 of it.
    assert await look_around(app) == []
    problem = (await state(client))["problem"]
    assert "This look back may cost up to $1.00, but only $0.20" in problem
    # Nothing was spent, so it was no try.
    await client.put("/api/budget", json={"limit_usd": "9"})
    assert len(await look_around(app)) == 1
    assert (await state(client))["problem"] is None


async def test_the_switch_names_the_cost_of_each(client: AsyncClient, app: FastAPI) -> None:
    shown = await client.get("/api/looking-back/switch/cost", params={"model": PAID})
    assert (shown.json()["usual_usd"], shown.json()["at_most_usd"]) == ("0.20000000", "1.00000000")


async def test_a_switch_turned_off_meanwhile_stops_the_start(
    client: AsyncClient, app: FastAPI
) -> None:
    await switch(client)
    run = await scored(client, app, days_ago=SETTLED)
    desk = app.state.look_backs
    prepared = await desk.prepare((await looks(client, run))["forecast_id"], FAKE)
    await switch(client, is_on=False)
    with pytest.raises(Exception, match="The switch has just been changed"):
        await desk.start(prepared, by_itself=True)


async def test_a_price_question_is_looked_back_on_as_well(
    client: AsyncClient, app: FastAPI, closes: FakeCloses, fake: ScriptedFake
) -> None:
    fake.answer = lambda *_: None
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    run = await forecast_price(client, app, question["id"])
    await let_the_day_end(app, question["id"])
    await switch(client)
    closes.put(date.fromisoformat(question["day"]), "421.5")
    assert await app.state.recorder.record_due() == 1
    # The day itself is still ahead, whatever the test did to the close.
    assert await look_around(app) == []
    app.state.look_backs_by_itself.settled_after = -timedelta(days=30)
    assert len(await look_around(app)) == 1
    shown = (await looks(client, run, "closes_above"))["newest"]
    assert (shown["status"], shown["day_was_over"]) == ("done", False)
    assert "the share closed at 421.5000 USD" in fake.prompts[-1].user
    assert "Question closes_above: will the official closing price" in fake.prompts[-1].user


@pytest.mark.parametrize(
    ("report_at", "question", "end"),
    [
        # A Thursday before trading. The day after ends at midnight in New York.
        ("2027-01-21T12:00:00+00:00", "eps_beat", "2027-01-23T05:00:00+00:00"),
        ("2027-01-21T12:00:00+00:00", "beats_index", "2027-01-23T05:00:00+00:00"),
        # After trading, the first session that can react is the next one.
        ("2027-01-21T21:30:00+00:00", "eps_beat", "2027-01-23T05:00:00+00:00"),
        ("2027-01-21T21:30:00+00:00", "beats_index", "2027-01-24T05:00:00+00:00"),
        # On a Friday evening, that is Monday.
        ("2027-01-22T21:30:00+00:00", "beats_index", "2027-01-27T05:00:00+00:00"),
        # Beyond the calendar nobody knows the sessions, so the day of the report has to do.
        ("2029-03-01T21:30:00+00:00", "beats_index", "2029-03-03T05:00:00+00:00"),
    ],
)
async def test_when_the_day_after_the_result_ends(
    client: AsyncClient, app: FastAPI, report_at: str, question: str, end: str
) -> None:
    company = {"name": "Microsoft", "ticker": "MSFT", "country": "US"}
    company_id = (await client.post("/api/companies", json=company)).json()["id"]
    body = {"period": "2027-Q1", "report_at": report_at, "eps_basis": "gaap", "currency": "USD"}
    event = await client.post(f"/api/companies/{company_id}/events", json=body)
    async with app.state.sessions() as session:
        found = await company_and_end(session, event.json()["id"], Question(question))
    assert found == (company_id, datetime.fromisoformat(end))


class News(Source):
    name = "test-news"
    needs = "NOTHING"
    countries = frozenset(Country)

    @classmethod
    def from_settings(cls, settings: Settings, http: Http) -> "News | None":
        return None

    async def collect(self, company: Company, sessions: SessionFactory) -> int:
        return 0


async def test_news_go_on_after_a_result_only_where_there_is_a_forecast(
    client: AsyncClient, app: FastAPI
) -> None:
    async def covered() -> list[str]:
        collector = Collector([News()], app.state.sessions)
        return [company.ticker for company in await collector._missing_today(News())]

    run = await scored(client, app)
    unforecast = await add_event(client, "NON")
    await report_is_out(app, unforecast)
    assert await covered() == ["EXA"]
    await move_lock(app, run["id"], datetime.now(UTC) - timedelta(days=8))
    await report_is_out(app, run["event_id"], timedelta(days=5))
    assert await covered() == ["EXA"]
    await report_is_out(app, run["event_id"], timedelta(days=7))
    assert await covered() == []
