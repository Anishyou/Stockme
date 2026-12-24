"""From a question about the share price to its score, and what nobody can do in between."""

import asyncio
import hashlib
import json
import re
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import islice
from math import log, sqrt
from statistics import NormalDist
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from stockme.config import Settings
from stockme.db import (
    REPORT_NOT_OUT_YET,
    REPORT_TIME_PASSED,
    ROW_NEVER_CHANGES,
    TOO_LATE_TO_ASK,
    SessionFactory,
    error_code,
)
from stockme.main import create_app
from stockme.models import Country, Horizon
from stockme.questions.calendar import EXCHANGES
from stockme.questions.terms import usual_day
from stockme.sources import Http
from tests.helpers import (
    ALL_ROLES,
    PaidFake,
    ScriptedFake,
    add_event,
    add_lineup,
    document,
    is_judge,
    start_run,
)
from tests.price_helpers import (
    LAST_DAY,
    NEW_YORK,
    FakeCloses,
    add_microsoft,
    ask_price,
    every_day_one_percent,
    forecast_price,
    let_the_day_end,
    move_lock,
)

PAID = "openrouter:vendor/model"
PRICE = "0.4321"  # Of the market, and nothing else has this number.
NEXT_WEEK = usual_day(NEW_YORK, LAST_DAY, Horizon.WEEK)


class Market:
    """Polymarket asks about 420 and 430 dollars usually on the day of our weekly question."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.answer: httpx.Response | None = None
        self.day = NEXT_WEEK

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.answer:
            return self.answer
        named = f"{self.day:%B} {self.day.day}"
        rules = (
            'This market will resolve to "Yes" if the Close price for Microsoft Corporation '
            f"(MSFT) on {named}, {self.day.year} is higher than the listed price. Otherwise, "
            'this market will resolve to "No."\n\nIf the two specified prices are exactly equal, '
            'this market will resolve to "No".\n\nClosing prices will be used exactly.'
        )
        markets = [
            {
                "question": f"Will Microsoft (MSFT) close above ${level} on {named}?",
                "description": rules,
                "outcomes": '["Yes", "No"]',
                "outcomePrices": f'["{PRICE}", "0.5679"]',
                "bestBid": 0.4311,
                "bestAsk": 0.4331,
                "volume": "98765.25",
                "lastTradePrice": float(PRICE),
                "liquidity": "87654.25",
                "active": True,
                "closed": False,
                "acceptingOrders": True,
            }
            for level in (420, 430)
        ]
        page = {
            "slug": "msft-close-above",
            "title": f"Microsoft (MSFT) closes above ___ on {named}?",
            "endDate": f"{NEW_YORK.closing(self.day):%Y-%m-%dT%H:%M:%SZ}",
            "markets": markets,
        }
        return httpx.Response(200, json={"events": [page]})


@pytest.fixture
def closes() -> FakeCloses:
    closes = FakeCloses()
    closes.put(LAST_DAY, "420")
    return closes


@pytest.fixture
def market() -> Market:
    return Market()


@pytest.fixture
def paid() -> PaidFake:
    return PaidFake()


@pytest.fixture
async def app(
    settings: Settings, fake: ScriptedFake, paid: PaidFake, closes: FakeCloses, market: Market
) -> AsyncIterator[FastAPI]:
    settings = settings.model_copy(update={"save_market_prices": True})
    http = Http(httpx.MockTransport(market), pauses=(0.0, 0.0))
    app = create_app(settings, {"fake": fake, "openrouter": paid}, http, closes=closes)
    async with app.router.lifespan_context(app):
        app.state.runner.tools = replace(app.state.runner.tools, pauses=(0.0, 0.0))
        yield app


@pytest.fixture
def sessions(app: FastAPI) -> SessionFactory:
    factory: SessionFactory = app.state.sessions
    return factory


async def get(client: AsyncClient, path: str, **params: Any) -> Any:
    response = await client.get(f"/api/{path}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def results_of(client: AsyncClient, question: dict[str, Any]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = await get(client, f"price-questions/{question['id']}/results")
    return results


async def scoring_of(client: AsyncClient, run: dict[str, Any]) -> dict[str, Any]:
    scoring: dict[str, Any] = (await get(client, f"runs/{run['id']}"))["forecasts"][0]["scoring"]
    return scoring


def day_of(question: dict[str, Any]) -> date:
    return date.fromisoformat(question["day"])


async def refusal(sessions: SessionFactory, statement: str, *, replica: bool) -> str | None:
    async with sessions() as session:
        if replica:  # Switches ordinary triggers off.
            await session.execute(text("SET LOCAL session_replication_role = replica"))
        with pytest.raises(DBAPIError) as caught:
            await session.execute(text(statement))
            await session.commit()
        return error_code(caught.value)


async def test_from_a_question_to_a_score_by_itself(
    client: AsyncClient, app: FastAPI, closes: FakeCloses
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    assert (question["day"], question["horizon"]) == (NEXT_WEEK.isoformat(), "week")
    assert (question["level"], question["level_kind"]) == ("420.0000", "last_close")
    assert (question["last_close_day"], question["currency"]) == (LAST_DAY.isoformat(), "USD")
    assert question["state"] == "no_forecast"

    run = await forecast_price(client, app, question["id"])
    assert (run["status"], run["kind"], run["event_id"]) == ("done", "price", question["id"])
    assert run["prompt_version"] == "p2"
    assert run["price_question"]["level"] == "420.0000"
    [forecast] = run["forecasts"]
    assert (forecast["question"], forecast["index_name"]) == ("closes_above", None)
    assert (forecast["eps_estimate"], forecast["eps_basis"]) == (None, None)
    assert forecast["report_at"] == question["lock_before"]
    assert (forecast["locked_in_time"], len(forecast["votes"])) == (True, 3)
    assert forecast["scoring"]["not_scored_because"] == "not_reported_yet"
    assert (await get(client, f"price-questions/{question['id']}"))["state"] == "locked"

    # The day ends. Its close arrives days later, and nobody does anything.
    await let_the_day_end(app, question["id"])
    assert (await get(client, f"price-questions/{question['id']}"))["state"] == "result_missing"
    assert await app.state.recorder.record_due() == 0
    closes.put(NEXT_WEEK, "421.5")
    assert await app.state.recorder.record_due() == 1
    assert await app.state.recorder.record_due() == 0

    shown = await get(client, f"price-questions/{question['id']}")
    assert shown["state"] == "result_recorded"
    [result] = await results_of(client, question)
    assert (result["number"], result["close"], result["currency"]) == (1, "421.5000", "USD")
    assert (Decimal(result["shares"]), result["source"], result["reason"]) == (1, "made-up", None)

    scoring = await scoring_of(client, run)
    median = float(forecast["median"])
    assert (scoring["answer"], scoring["call"]) == (True, "right" if median > 0.5 else "wrong")
    board = await get(client, "lab/scoreboard", question="closes_above", horizon="week")
    assert (board["horizon"], board["level"]) == ("week", "last_close")
    assert board["events_with_result"] == 1
    [row] = board["versions"]
    assert (row["prompt_version"], row["events"]) == ("p2", 1)
    assert row["mean_brier"]["median"] == pytest.approx((1 - median) ** 2)
    # One close says nothing about how much the share moves.
    assert row["base_rate"] is None
    assert sum(row["without_base_rate"].values()) == 1


async def scoreboard_row(client: AsyncClient, **more: str) -> dict[str, Any]:
    params = {"question": "closes_above", "horizon": "week", **more}
    [row] = (await get(client, "lab/scoreboard", **params))["versions"]
    return dict(row)


@pytest.mark.parametrize("level", [None, "424.2"])
async def test_the_price_alone_is_the_forecaster_to_beat(
    client: AsyncClient, app: FastAPI, closes: FakeCloses, level: str | None
) -> None:
    """The share moves by one percent a day and has five sessions left."""
    for day, close in every_day_one_percent(LAST_DAY, 420).items():
        closes.put(day, close)
    body = {"horizon": "week"} | ({"level": level} if level else {})
    question = await ask_price(client, await add_microsoft(client), **body)
    run = await forecast_price(client, app, question["id"])
    await let_the_day_end(app, question["id"])
    await move_lock(app, run["id"], NEW_YORK.closing(LAST_DAY))
    closes.put(NEXT_WEEK, "430")
    closes.put(LAST_DAY + timedelta(days=1), "500")  # Nobody knew this at the lock.
    assert await app.state.recorder.record_due() == 1

    kind = {"level": "chosen"} if level else {}
    row = await scoreboard_row(client, **kind)
    below = NormalDist().cdf(log(424.2 / 420) / (log(1.01) * sqrt(5))) if level else 0.5
    assert row["base_rate"]["mean_brier"] == pytest.approx(below**2, abs=1e-5)
    assert row["base_rate"]["comparison"]["shared_events"] == 1
    assert row["without_base_rate"] == {"during_trading": 0, "closes_missing": 0}

    # The same forecast, but locked while the share was traded.
    await move_lock(app, run["id"], NEW_YORK.closing(LAST_DAY) - timedelta(minutes=1))
    row = await scoreboard_row(client, **kind)
    assert (row["events"], row["base_rate"]) == (1, None)
    assert row["without_base_rate"] == {"during_trading": 1, "closes_missing": 0}


async def test_two_versions_that_locked_on_different_days_are_no_pair(
    client: AsyncClient, app: FastAPI, closes: FakeCloses
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    lineups = [await add_lineup(client, "judge"), await add_lineup(client, "news", "judge")]
    first, second = [
        await forecast_price(client, app, question["id"], lineup_id) for lineup_id in lineups
    ]
    await let_the_day_end(app, question["id"])
    closes.put(NEXT_WEEK, "430")
    assert await app.state.recorder.record_due() == 1
    evening = NEW_YORK.closing(LAST_DAY)
    # Hours later in the same evening. Until those hours have passed it is the real lock, since
    # a moment that is still to come would be after the deadline and count nowhere.
    later = min(
        datetime.fromisoformat(second["forecasts"][0]["locked_at"]), evening + timedelta(hours=3)
    )
    ask = {"question": "closes_above", "horizon": "week"}
    names = {"first": f"{lineups[0]}:p2", "second": f"{lineups[1]}:p2"}

    async def pairs() -> tuple[int, int]:
        duel = await get(client, "lab/compare", **ask, **names)
        board = await get(client, "lab/leaderboard", **ask)
        assert board["different_sessions"] == 0  # The same judge, so its first answer counts.
        return duel["comparison"]["shared_events"], duel["different_sessions"]

    await move_lock(app, first["id"], evening)
    await move_lock(app, second["id"], later)
    assert await pairs() == (1, 0)
    await move_lock(app, first["id"], evening - timedelta(minutes=1))
    assert await pairs() == (0, 1)


async def test_goes_up_locks_within_two_sessions_and_a_chosen_level_later(
    client: AsyncClient,
) -> None:
    company_id = await add_microsoft(client)
    *_, third = islice(NEW_YORK.sessions_after(LAST_DAY), 3)
    for horizon in ("month", "quarter"):
        question = await ask_price(client, company_id, horizon=horizon)
        assert datetime.fromisoformat(question["lock_before"]) == NEW_YORK.opening(third)
        chosen = await ask_price(client, company_id, horizon=horizon, level="430")
        assert chosen["lock_before"] > question["lock_before"]


async def test_after_the_calendar_nothing_can_be_asked(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def clock(_: object) -> datetime:
        return datetime(2029, 1, 3, 12, tzinfo=UTC)

    company_id = await add_microsoft(client)
    monkeypatch.setattr("stockme.api.price_questions.database_clock", clock)
    path = f"/api/companies/{company_id}/price-questions"
    response = await client.post(path, json={"horizon": "week"})
    assert (response.status_code, "only known" in response.text) == (422, True)


async def test_the_recorder_works_by_itself_while_the_app_is_up(
    client: AsyncClient, app: FastAPI, closes: FakeCloses
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    await let_the_day_end(app, question["id"])
    closes.put(NEXT_WEEK, "421.5")
    await app.state.recorder.close()
    app.state.recorder.start()
    async with asyncio.timeout(10):
        while not await results_of(client, question):
            pass


async def test_the_statement_names_the_exact_question(client: AsyncClient, app: FastAPI) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="month", level="450.5")
    [forecast] = (await forecast_price(client, app, question["id"]))["forecasts"]
    assert hashlib.sha256(forecast["statement"].encode()).hexdigest() == forecast["digest"]
    said = json.loads(forecast["statement"])
    assert said["asked"] == f"Will Microsoft (MSFT) close above 450.5000 USD on {question['day']}?"
    assert (said["level"], said["level_kind"], said["horizon"]) == ("450.5000", "chosen", "month")
    assert said["day"] == question["day"]
    # What the agents were told, so the digest covers it.
    assert (said["last_close"], said["last_close_day"]) == ("420.0000", LAST_DAY.isoformat())
    lock_before = datetime.fromisoformat(question["lock_before"])
    assert datetime.fromisoformat(said["lock_before"]) == lock_before
    assert not {"period", "index", "eps_estimate", "eps_basis", "report_at"} & said.keys()


async def test_what_agents_are_told(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake, closes: FakeCloses
) -> None:
    company_id = await add_microsoft(client)
    lineup_id = await add_lineup(client, *ALL_ROLES)
    usual = await ask_price(client, company_id, horizon="week")
    chosen = await ask_price(client, company_id, horizon="week", level="455")
    # A newer close, after a split. Mixed with the level, it would mislead.
    closes.put(NEXT_WEEK, "211", ticker="MSFT")
    closes.put(LAST_DAY, "420", "210")
    told = []
    for question in (usual, chosen):
        fake.prompts.clear()
        await forecast_price(client, app, question["id"], lineup_id)
        told.append([f"{prompt.system}\n{prompt.user}" for prompt in fake.prompts])

    first, second = told
    assert (len(first), len(second)) == (8, 8)
    # Both kinds read alike. Only the level differs, besides the random mark around the material.
    alike = [
        sorted(
            re.sub("DATA [0-9a-f]{16}", "DATA", words)
            .replace(f"Level: {level}.0000 USD", "Level")
            .replace(f"be above {level}.0000 USD", "be above the level")
            for words in told_about
        )
        for level, told_about in ((420, first), (455, second))
    ]
    assert alike[0] == alike[1]
    assert all("Level\n" in words and "be above the level?" in words for words in alike[0])
    for words in (*first, *second):
        assert f"Last close when the question was asked: 420.0000 USD on {LAST_DAY}\n" in words
        assert f"count in the shares of {LAST_DAY}" in words
        assert "Exactly the level counts as no" in words
        for trace in ("olymarket", "EPS", "beats_index", "earnings report", "S&P"):
            assert trace not in words
        assert usual["day"] in words


async def test_judges_answer_the_new_question_only(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    await forecast_price(client, app, question["id"])
    [schema, *others] = [prompt.schema for prompt in fake.prompts if is_judge(prompt)]
    assert set(schema["properties"]) == {"reason", "closes_above"}
    assert others == [schema, schema]


async def test_the_market_price_stays_hidden_until_the_lock(
    client: AsyncClient, app: FastAPI, market: Market, paid: PaidFake, sessions: SessionFactory
) -> None:
    traces = [PRICE, "0.4311", "0.4331", "98765.25", "87654.25", "polymarket.com", "msft-close"]
    company_id = await add_microsoft(client)
    listed = await get(client, f"companies/{company_id}/market-questions")
    assert "held back" in listed["note"]
    keys = {"day", "level", "horizon", "traded", "can_ask", "reason", "code", "question_id"}
    assert [set(q) for q in listed["questions"]] == [keys, keys]
    offered = listed["questions"][1]
    assert (offered["level"], offered["horizon"], offered["can_ask"]) == ("430", "week", True)
    assert (offered["traded"], offered["question_id"]) == (True, None)

    question = await ask_price(client, company_id, day=offered["day"], level=offered["level"])
    again = await get(client, f"companies/{company_id}/market-questions")
    assert [q["question_id"] for q in again["questions"]] == [None, question["id"]]

    seen: list[str] = []

    async def look() -> None:
        for path in ("price-questions", f"price-questions/{question['id']}/runs", "runs/1"):
            seen.append((await client.get(f"/api/{path}")).text)
        async with sessions() as session:
            for table in ("runs", "price_questions", "agent_calls", "market_prices"):
                seen.extend(await session.scalars(text(f"SELECT t::text FROM {table} t")))

    paid.answer = lambda _, __: look()
    before = len(market.requests)
    assert (await client.put("/api/budget", json={"limit_usd": "100"})).status_code == 200
    lineup_id = await add_lineup(client, *ALL_ROLES, model=PAID)
    run = await forecast_price(client, app, question["id"], lineup_id)
    assert len(market.requests) == before + 1

    said = [f"{prompt.system}\n{prompt.user}" for prompt in paid.prompts]
    assert (len(said), len(seen) > 8) == (8, True)
    for words in (json.dumps(listed), json.dumps(again), *said, *seen):
        assert not [trace for trace in traces if trace in words]

    [forecast] = run["forecasts"]
    saved = forecast["market"]
    assert (saved["status"], Decimal(saved["price"])) == ("saved", Decimal(PRICE))
    assert (saved["day"], saved["level"], saved["eps"]) == (question["day"], "430.0000", None)
    fetched_at, locked_at = (
        datetime.fromisoformat(at) for at in (saved["fetched_at"], forecast["locked_at"])
    )
    assert fetched_at > locked_at


async def test_a_market_that_is_too_near_says_so_in_a_fixed_word(
    client: AsyncClient, market: Market
) -> None:
    market.day = next(NEW_YORK.sessions_after(LAST_DAY))
    company_id = await add_microsoft(client)
    listed = await get(client, f"companies/{company_id}/market-questions")
    assert [(q["can_ask"], q["code"]) for q in listed["questions"]] == [(False, "too_near")] * 2


async def test_german_shares_have_no_market(client: AsyncClient, market: Market) -> None:
    company_id = await add_microsoft(client, name="SAP", ticker="SAP", country="DE")
    answer = await get(client, f"companies/{company_id}/market-questions")
    assert (answer["questions"], market.requests) == ([], [])


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(500),
        httpx.Response(200, text="<html>secret"),
        httpx.Response(200, json=["secret"]),
    ],
)
async def test_no_market_answer_can_break_the_list(
    client: AsyncClient, market: Market, answer: httpx.Response
) -> None:
    company_id = await add_microsoft(client)
    market.answer = answer
    response = await client.get(f"/api/companies/{company_id}/market-questions")
    assert response.status_code == 502
    assert "secret" not in response.text


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"horizon": "week", "day": "2027-01-15"},
        {"horizon": "year"},
        {"horizon": "week", "level": "0"},
        {"horizon": "week", "level": "NaN"},
        {"horizon": "week", "level": "4201"},
        {"horizon": "week", "level": "41.9"},
        {"horizon": "week", "level": "420.00001"},
        {"day": "2020-01-02"},
        {"horizon": "week", "last_close": "1"},
    ],
)
async def test_questions_that_make_no_sense(client: AsyncClient, body: dict[str, Any]) -> None:
    company_id = await add_microsoft(client)
    response = await client.post(f"/api/companies/{company_id}/price-questions", json=body)
    assert response.status_code == 422, response.text
    assert await get(client, "price-questions") == []


async def test_a_question_exists_once(client: AsyncClient) -> None:
    company_id = await add_microsoft(client)
    first = await ask_price(client, company_id, horizon="week")
    path = f"/api/companies/{company_id}/price-questions"
    # The same, once by its day and with the level written out.
    for body in ({"horizon": "week"}, {"day": first["day"], "level": "420"}):
        response = await client.post(path, json=body)
        assert response.status_code == 409
        assert f"number {first['id']}" in response.text
    many = await asyncio.gather(*(client.post(path, json={"horizon": "month"}) for _ in range(4)))
    assert sorted(response.status_code for response in many) == [201, 409, 409, 409]


async def test_without_a_known_and_recent_close_nothing_can_be_asked(
    client: AsyncClient, closes: FakeCloses
) -> None:
    company_id = await add_microsoft(client)

    async def refused() -> str:
        path = f"/api/companies/{company_id}/price-questions"
        response = await client.post(path, json={"horizon": "week"})
        assert response.status_code == 409
        return response.text

    closes.prices.clear()
    assert "No closing price" in await refused()
    closes.put(LAST_DAY - timedelta(days=10), "400")
    assert "too old" in await refused()
    closes.put(LAST_DAY, "400", currency="EUR")
    assert "not in USD" in await refused()


async def test_without_a_source_of_prices_the_api_says_so(settings: Settings) -> None:
    app = create_app(settings, {})
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client,
    ):
        path = f"/api/companies/{await add_microsoft(client)}/price-questions"
        response = await client.post(path, json={"horizon": "week"})
        assert (response.status_code, "daily prices" in response.text) == (409, True)
        assert await get(client, "price-questions") == []


async def test_xetra_has_its_own_days_and_money(client: AsyncClient, closes: FakeCloses) -> None:
    company_id = await add_microsoft(client, name="SAP", ticker="SAP", country="DE")
    xetra = EXCHANGES[Country.DE]
    last = next(iter(xetra.ended_sessions(datetime.now(UTC))))
    closes.put(last, "210.35", ticker="SAP", currency="EUR")
    question = await ask_price(client, company_id, horizon="month")
    assert question["day"] == usual_day(xetra, last, Horizon.MONTH).isoformat()
    assert (question["currency"], question["level"]) == ("EUR", "210.3500")


async def test_lists_and_unknown_numbers(client: AsyncClient, app: FastAPI) -> None:
    company_id = await add_microsoft(client)
    event_id = await add_event(client)
    month = await ask_price(client, company_id, horizon="month")
    week = await ask_price(client, company_id, horizon="week")
    assert len({event_id, month["id"], week["id"]}) == 3  # They share one row of numbers.

    listed = await get(client, "price-questions")
    assert [q["id"] for q in listed] == [week["id"], month["id"]]
    await let_the_day_end(app, week["id"])
    assert [q["id"] for q in await get(client, "price-questions", upcoming=True)] == [month["id"]]
    assert await get(client, "price-questions", company_id=company_id + 1) == []

    body = {"lineup_id": await add_lineup(client, "judge"), "documents": [document()]}
    for number in (event_id, 999):
        assert (await client.get(f"/api/price-questions/{number}")).status_code == 404
        path = f"/api/price-questions/{number}/runs"
        assert (await client.post(path, json=body)).status_code == 404
        assert (await client.get(path)).status_code == 404
    path = f"/api/events/{month['id']}/runs"
    assert (await client.post(path, json=body)).status_code == 404
    assert [event["id"] for event in await get(client, "events")] == [event_id]


async def test_a_run_that_starts_or_locks_too_late(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    lineup_id = await add_lineup(client, "judge")
    await let_the_day_end(app, question["id"], lock_ago=-1)
    fake.delay = 1.2
    run = await forecast_price(client, app, question["id"], lineup_id)
    assert (run["status"], run["forecasts"]) == ("failed", [])
    assert "deadline of this question" in run["error"]
    assert (await get(client, f"price-questions/{question['id']}"))["state"] == "result_missing"

    body = {"lineup_id": lineup_id, "documents": [document()]}
    response = await client.post(f"/api/price-questions/{question['id']}/runs", json=body)
    assert (response.status_code, "deadline" in response.text) == (409, True)


@pytest.mark.parametrize("replica", [False, True])
async def test_nobody_moves_a_question_or_a_result(
    client: AsyncClient,
    app: FastAPI,
    sessions: SessionFactory,
    closes: FakeCloses,
    replica: bool,
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    run = await forecast_price(client, app, question["id"])
    early = (
        "INSERT INTO price_results (question_id, close, shares, currency, source) "
        f"VALUES ({question['id']}, 500, 1, 'USD', 'me')"
    )
    assert await refusal(sessions, early, replica=replica) == REPORT_NOT_OUT_YET
    await let_the_day_end(app, question["id"])
    closes.put(NEXT_WEEK, "421")
    assert await app.state.recorder.record_due() == 1

    for statement in (
        "UPDATE price_questions SET level = 1",
        "UPDATE price_questions SET lock_before = lock_before + interval '1 hour'",
        "DELETE FROM price_questions",
        "TRUNCATE price_questions CASCADE",
        "UPDATE price_results SET close = 1",
        "DELETE FROM price_results",
        "TRUNCATE price_results",
        "UPDATE subjects SET kind = 'earnings'",
        "TRUNCATE subjects CASCADE",
        "UPDATE forecasts SET median = 0.9",
        "DELETE FROM forecasts",
    ):
        code = await refusal(sessions, statement, replica=replica)
        assert code == ROW_NEVER_CHANGES, statement

    # A forecast after the deadline, with a time that somebody made up.
    async with sessions.begin() as session:
        await session.execute(
            text(
                "INSERT INTO runs (event_id, lineup_id, status, budget_usd, currency, "
                "prompt_version, started_at) SELECT event_id, lineup_id, 'running', 1, currency, "
                "'p1', started_at FROM runs LIMIT 1"
            )
        )
    late = """
        INSERT INTO forecasts (run_id, event_id, question, median, geometric_mean, mean, currency,
            report_at, locked_at, statement, digest)
        SELECT r.id, r.event_id, 'closes_above', 0.9, 0.9, 0.9, 'USD', q.lock_before,
            q.lock_before - interval '1 hour', f.statement, f.digest
        FROM forecasts f, runs r JOIN price_questions q ON q.id = r.event_id
        WHERE r.status = 'running' LIMIT 1
    """
    assert await refusal(sessions, late, replica=replica) == REPORT_TIME_PASSED
    digest = (await get(client, f"runs/{run['id']}"))["forecasts"][0]["digest"]
    assert digest == run["forecasts"][0]["digest"]


async def test_nobody_asks_about_what_is_already_decided(
    client: AsyncClient, sessions: SessionFactory
) -> None:
    company_id = await add_microsoft(client)
    statement = f"""
        INSERT INTO price_questions (company_id, day, level, level_kind, last_close,
            last_close_day, currency, horizon, lock_before, closes_at, created_at)
        VALUES ({company_id}, current_date + 1, 1, 'last_close', 1, current_date - 9, 'USD',
            'week', now() - interval '1 second', now() + interval '1 day', now() - interval '9 day')
    """
    for replica in (False, True):
        assert await refusal(sessions, statement, replica=replica) == TOO_LATE_TO_ASK


@pytest.mark.parametrize(
    ("close", "adjusted_before", "shares", "outcome"),
    [
        ("420", "420", "1", False),  # Exactly the level.
        ("420.0001", "420", "1", True),
        ("419", "410", "1", False),  # A dividend is not added back.
        ("215", "210", "2", True),  # Two for one: 430 in the shares of the question.
        ("4190", "4200", "0.1", False),  # One for ten.
        ("2520", "2520", "0.1666666667", False),  # One for six, and exactly the level.
        ("6300", "6300", "0.0666666667", False),  # One for fifteen.
        ("6300.01", "6300", "0.0666666667", True),
    ],
)
async def test_level_and_close_count_the_same_shares(
    client: AsyncClient,
    app: FastAPI,
    closes: FakeCloses,
    close: str,
    adjusted_before: str,
    shares: str,
    outcome: bool,
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    run = await forecast_price(client, app, question["id"])
    await let_the_day_end(app, question["id"])
    closes.put(LAST_DAY, "420", adjusted_before)
    closes.put(NEXT_WEEK, close)
    assert await app.state.recorder.record_due() == 1
    [result] = await results_of(client, question)
    assert Decimal(result["shares"]) == Decimal(shares)
    assert (await scoring_of(client, run))["answer"] is outcome


async def test_a_split_that_the_source_has_not_worked_in_waits(
    client: AsyncClient, app: FastAPI, closes: FakeCloses
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    await let_the_day_end(app, question["id"])
    closes.put(NEXT_WEEK, "212")
    assert await app.state.recorder.record_due() == 0
    path = f"/api/price-questions/{question['id']}/recheck"
    answer = (await client.post(path, json={"reason": "Impatient"})).json()
    assert "shares were split" in answer.pop("note")
    assert answer == {"outcome": "splits_unknown", "result": None}

    closes.put(LAST_DAY, "420", "210")
    closes.put(NEXT_WEEK + timedelta(days=1), "213")
    assert await app.state.recorder.record_due() == 1
    assert [Decimal(r["shares"]) for r in await results_of(client, question)] == [2]


async def test_a_fall_that_was_no_split_counts_after_five_more_sessions(
    client: AsyncClient, app: FastAPI, closes: FakeCloses
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    await let_the_day_end(app, question["id"])
    closes.put(NEXT_WEEK, "212")
    # Until then, the source could still work a split in.
    *early, fifth = islice(NEW_YORK.sessions_after(NEXT_WEEK), 5)
    for day in early:
        closes.put(day, "213")
        assert await app.state.recorder.record_due() == 0
    closes.put(fifth, "213")
    assert await app.state.recorder.record_due() == 1
    assert [Decimal(r["shares"]) for r in await results_of(client, question)] == [1]


async def test_a_corrected_close_becomes_a_correction(
    client: AsyncClient, app: FastAPI, closes: FakeCloses
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    path = f"/api/price-questions/{question['id']}/recheck"
    run = await forecast_price(client, app, question["id"])
    early = await client.post(path, json={"reason": "Now"})
    assert (early.status_code, "not ended" in early.text) == (409, True)

    await let_the_day_end(app, question["id"])
    no_close = (await client.post(path, json={"reason": "Now"})).json()
    assert no_close == {"outcome": "no_close", "result": None}
    closes.put(NEXT_WEEK, "421")
    recorder = app.state.recorder
    # Two at the same moment make one result.
    assert sum(await asyncio.gather(recorder.record_due(), recorder.record_due())) == 1
    assert len(await results_of(client, question)) == 1

    assert (await client.post(path, json={"reason": "Again"})).json()["outcome"] == "same"
    closes.put(NEXT_WEEK, "419.5")
    assert await recorder.record_due() == 0  # A correction needs somebody with a reason.
    assert (await client.post(path, json={})).status_code == 422
    fixed = (await client.post(path, json={"reason": "The source corrected it"})).json()
    assert (fixed["outcome"], fixed["result"]["number"]) == ("new", 2)
    assert [(r["close"], r["reason"]) for r in await results_of(client, question)] == [
        ("419.5000", "The source corrected it"),
        ("421.0000", None),
    ]
    assert (await scoring_of(client, run))["answer"] is False


async def test_one_odd_price_does_not_hold_up_the_others(
    client: AsyncClient, app: FastAPI, closes: FakeCloses, caplog: pytest.LogCaptureFixture
) -> None:
    company_id = await add_microsoft(client)
    odd = await ask_price(client, company_id, horizon="week")
    good = await ask_price(client, company_id, horizon="month")
    for question in (odd, good):
        await let_the_day_end(app, question["id"])
    closes.put(day_of(odd), "421", source="x" * 500)
    closes.put(day_of(good), "421")
    assert await app.state.recorder.record_due() == 1
    assert (await get(client, f"price-questions/{good['id']}"))["state"] == "result_recorded"
    assert "xxx" not in caplog.text


async def test_only_the_first_forecast_of_a_version_counts_and_no_late_one(
    client: AsyncClient, app: FastAPI, closes: FakeCloses
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    lineup_id = await add_lineup(client, "judge")
    first = await forecast_price(client, app, question["id"], lineup_id)
    second = await forecast_price(client, app, question["id"], lineup_id)
    listed = await get(client, f"price-questions/{question['id']}/runs")
    assert [(r["id"], r["counts_for"]) for r in listed] == [
        (second["id"], []),
        (first["id"], ["closes_above"]),
    ]
    await let_the_day_end(app, question["id"], lock_ago=86_400)  # Now both locked too late.
    closes.put(NEXT_WEEK, "421")
    assert await app.state.recorder.record_due() == 1
    board = await get(client, "lab/scoreboard", question="closes_above", horizon="week")
    [row] = board["versions"]
    assert (row["events"], row["runs"], row["mean_brier"]) == (0, 2, None)
    assert (row["left_out"]["locked_late"], row["left_out"]["not_first_run"]) == (1, 1)


async def test_scores_never_mix_kinds_horizons_or_levels(
    client: AsyncClient, app: FastAPI, closes: FakeCloses
) -> None:
    company_id = await add_microsoft(client)
    lineup_id = await add_lineup(client, "judge", "judge")
    bodies = ({"horizon": "week"}, {"horizon": "month"}, {"horizon": "week", "level": "300"})
    for question in [await ask_price(client, company_id, **body) for body in bodies]:
        await forecast_price(client, app, question["id"], lineup_id)
        await let_the_day_end(app, question["id"])
        closes.put(day_of(question), "421")
    earnings = await start_run(client, await add_event(client), "judge")
    await app.state.runner.wait(earnings["id"])
    assert await app.state.recorder.record_due() == 3

    async def board(**params: Any) -> dict[str, Any]:
        answer: dict[str, Any] = await get(client, "lab/scoreboard", **params)
        return answer

    wanted: list[tuple[dict[str, str], int]] = [
        ({"horizon": "week"}, 1),
        ({"horizon": "month"}, 1),
        ({"horizon": "quarter"}, 0),
        ({"horizon": "week", "level": "chosen"}, 1),
    ]
    for params, count in wanted:
        shown = await board(question="closes_above", **params)
        # A version is only listed where it has runs, with the cost of these runs.
        assert (shown["events_with_result"], len(shown["versions"])) == (count, count), params
        assert [(v["events"], v["runs"]) for v in shown["versions"]] == [(1, 1)] * count
    [row] = (await board(question="eps_beat"))["versions"]
    assert row["prompt_version"] == "1"

    for path in ("compare?first=1:1&second=2:1&", "calibration?version=1:1&", "leaderboard?"):
        response = await client.get(f"/api/lab/{path}question=closes_above")
        assert (response.status_code, "horizon" in response.text) == (422, True)
    refused = await client.get("/api/lab/scoreboard?question=eps_beat&horizon=week")
    assert refused.status_code == 422
    params = {"question": "closes_above", "horizon": "week"}
    version = f"{lineup_id}:p2"
    assert (await get(client, "lab/calibration", version=version, **params))["horizon"] == "week"
    ranking = await get(client, "lab/leaderboard", lineup_id=lineup_id, **params)
    assert ranking["entries"][0]["forecasts"] == 1


async def test_the_cost_is_known_before_and_the_monthly_budget_holds(
    client: AsyncClient, app: FastAPI, paid: PaidFake
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    path = f"price-questions/{question['id']}/estimate"

    async def cost(*agents: tuple[str, str]) -> Any:
        body = {"agents": [{"role": role, "model": model} for role, model in agents]}
        response = await client.post(f"/api/{path}", json=body)
        assert response.status_code == 200, response.text
        return response.json()

    free = await cost(("news", "fake:steady"), ("judge", "fake:steady"))
    assert (free["can_start"], free["blocked_by"]) == (True, None)
    assert Decimal(free["estimate"]["estimated_usd"]) == 0

    costly = await cost(("news", PAID), ("judge", PAID))
    assert (costly["can_start"], costly["blocked_by"]) == (False, "no_budget")
    assert (await client.get("/api/lineups")).json() == []  # Nothing is saved for a price.
    lineup_id = await add_lineup(client, "news", "judge", model=PAID)
    body = {"lineup_id": lineup_id, "documents": [document()]}
    response = await client.post(f"/api/price-questions/{question['id']}/runs", json=body)
    assert (response.status_code, "monthly budget" in response.text) == (409, True)
    assert paid.prompts == []

    await let_the_day_end(app, question["id"])
    assert (await cost(("judge", PAID)))["blocked_by"] == "deadline_passed"
    no_judge = {"agents": [{"role": "news", "model": PAID}]}
    assert (await client.post(f"/api/{path}", json=no_judge)).status_code == 422


async def test_the_cost_is_known_before_the_question_is_stored(
    client: AsyncClient, paid: PaidFake
) -> None:
    company_id = await add_microsoft(client)
    path = f"/api/companies/{company_id}/price-questions/estimate"

    def body(model: str) -> dict[str, Any]:
        return {"horizon": "week", "agents": [{"role": "judge", "model": model}]}

    free = await client.post(path, json=body("fake:one"))
    assert free.status_code == 200
    assert (free.json()["can_start"], free.json()["blocked_by"]) == (True, None)
    costly = (await client.post(path, json=body(PAID))).json()
    assert (costly["can_start"], costly["blocked_by"]) == (False, "no_budget")
    assert (await client.put("/api/budget", json={"limit_usd": "10"})).status_code == 200
    ready = (await client.post(path, json=body(PAID))).json()
    assert (ready["can_start"], ready["counting"]["word"]) == (True, "first")
    assert await get(client, "price-questions") == []
    assert paid.prompts == []

    question = await ask_price(client, company_id, horizon="week")
    agents = {"agents": body(PAID)["agents"]}
    response = await client.post(f"/api/price-questions/{question['id']}/estimate", json=agents)
    stored = response.json()
    assert stored["estimate"] == ready["estimate"]
    assert stored["counting"] == ready["counting"]
    refused = await client.post(path, json=body("fake:one"))
    assert (refused.status_code, refused.json()["code"]) == (409, "asked_already")
    assert refused.json()["question_id"] == question["id"]


async def test_news_are_collected_daily_while_a_question_is_open(
    client: AsyncClient, app: FastAPI
) -> None:
    company_id = await add_microsoft(client)
    news = SimpleNamespace(name="news", countries={Country.US}, without_event=False)

    async def due() -> list[int]:
        return [company.id for company in await app.state.collector._missing_today(news)]

    assert await due() == []
    question = await ask_price(client, company_id, horizon="week")
    assert await due() == [company_id]
    await let_the_day_end(app, question["id"])
    assert await due() == []
