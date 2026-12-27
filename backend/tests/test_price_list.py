"""What the screens of 025 need: a preview, fixed words for refusals, and a list that says more."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Collection
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import islice
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.api import price_questions
from stockme.config import Settings
from stockme.lab.glance import Glance, glance_at
from stockme.main import create_app
from stockme.models import Country, PriceQuestion
from stockme.questions.asking import refuse_the_same
from stockme.questions.calendar import EXCHANGES
from stockme.sources import Http
from tests.helpers import PaidFake, ScriptedFake, add_event, add_lineup, start_run
from tests.price_helpers import (
    LAST_DAY,
    NEW_YORK,
    FakeCloses,
    add_microsoft,
    ask_price,
    forecast_price,
    let_the_day_end,
    move_lock,
)

*_, DAY_BEFORE = islice(NEW_YORK.ended_sessions(datetime.now(UTC)), 2)
COMING = list(islice(NEW_YORK.sessions_after(LAST_DAY), 90))
EVENING = NEW_YORK.closing(LAST_DAY) + timedelta(minutes=1)
NOTHING_MORE = {"question_id": None, "last_close": None, "last_close_day": None, "currency": None}


@pytest.fixture
def closes() -> FakeCloses:
    closes = FakeCloses()
    closes.put(LAST_DAY, "420")
    return closes


@pytest.fixture
def paid() -> PaidFake:
    return PaidFake()


@pytest.fixture
async def app(
    settings: Settings, fake: ScriptedFake, paid: PaidFake, closes: FakeCloses
) -> AsyncIterator[FastAPI]:
    http = Http(httpx.MockTransport(lambda _: httpx.Response(500)), pauses=(0.0, 0.0))
    app = create_app(settings, {"fake": fake, "openrouter": paid}, http, closes=closes)
    async with app.router.lifespan_context(app):
        yield app


async def preview(client: AsyncClient, company_id: int, **wish: Any) -> httpx.Response:
    return await client.get(f"/api/companies/{company_id}/price-questions/preview", params=wish)


async def ask(client: AsyncClient, company_id: int, **body: Any) -> httpx.Response:
    return await client.post(f"/api/companies/{company_id}/price-questions", json=body)


async def listed(client: AsyncClient) -> list[dict[str, Any]]:
    response = await client.get("/api/price-questions")
    assert response.status_code == 200, response.text
    questions: list[dict[str, Any]] = response.json()
    return questions


async def stored(app: FastAPI) -> int:
    async with app.state.sessions() as session:
        count: int = await session.scalar(text("SELECT count(*) FROM subjects"))
        return count


WISHES: list[dict[str, Any]] = [
    {"horizon": "week"},
    {"horizon": "quarter", "level": "450.5"},
    {"horizon": "month", "level": "420"},  # The last close, only written out.
    {"day": COMING[9].isoformat()},
]


@pytest.mark.parametrize("wish", WISHES)
async def test_the_preview_is_what_will_be_asked(
    client: AsyncClient, app: FastAPI, wish: dict[str, Any]
) -> None:
    company_id = await add_microsoft(client)
    response = await preview(client, company_id, **wish)
    assert response.status_code == 200, response.text
    seen = response.json()
    assert set(seen) == {
        *("day", "level", "level_kind", "last_close", "last_close_day"),
        *("currency", "horizon", "lock_before", "closes_at"),
    }
    assert await stored(app) == 0

    question = await ask_price(client, company_id, **wish, seen=seen)
    assert {key: question[key] for key in seen} == seen


async def test_a_level_is_shown_as_it_will_be_stored(client: AsyncClient) -> None:
    company_id = await add_microsoft(client)
    seen = (await preview(client, company_id, horizon="week", level="5e2")).json()
    question = await ask_price(client, company_id, horizon="week", level="5e2", seen=seen)
    [row] = await listed(client)
    assert (seen["level"], question["level"], row["level"]) == ("500.0000",) * 3


async def with_another_close(app: FastAPI, client: AsyncClient, closes: FakeCloses) -> None:
    closes.put(LAST_DAY, "42", currency="EUR")


async def with_an_old_close(app: FastAPI, client: AsyncClient, closes: FakeCloses) -> None:
    closes.prices.clear()
    closes.put(date(2026, 1, 5), "42")


async def with_no_close(app: FastAPI, client: AsyncClient, closes: FakeCloses) -> None:
    closes.prices.clear()


async def without_a_source(app: FastAPI, client: AsyncClient, closes: FakeCloses) -> None:
    app.state.closes = None


async def asked_before(app: FastAPI, client: AsyncClient, closes: FakeCloses) -> None:
    await ask_price(client, 1, horizon="week")


Before = Callable[[FastAPI, AsyncClient, FakeCloses], Any]
WEEK = {"horizon": "week"}
LAST = {"last_close": "420", "last_close_day": LAST_DAY.isoformat(), "currency": "USD"}


@pytest.mark.parametrize(
    ("before", "wish", "status", "code", "more"),
    [
        (without_a_source, WEEK, 409, "no_source", {}),
        (with_no_close, WEEK, 409, "no_close", {}),
        (
            with_an_old_close,
            WEEK,
            409,
            "close_too_old",
            {"last_close": "42", "last_close_day": "2026-01-05", "currency": "USD"},
        ),
        (
            with_another_close,
            WEEK,
            409,
            "other_currency",
            LAST | {"last_close": "42", "currency": "EUR"},
        ),
        (asked_before, WEEK, 409, "asked_already", {"question_id": 1}),
        (None, {"day": "2020-01-02"}, 422, "no_trading_day", {}),
        (None, {"day": "2027-01-02"}, 422, "no_trading_day", {}),
        (None, {"day": COMING[0].isoformat()}, 422, "too_near", {}),
        (None, {"day": COMING[80].isoformat()}, 422, "too_far", {}),
        (None, {"day": "2035-01-03"}, 422, "outside_calendar", {}),
        (None, WEEK | {"level": "4201"}, 422, "level_too_far", LAST),
    ],
)
async def test_every_refusal_has_a_fixed_word_in_both_places(
    client: AsyncClient,
    app: FastAPI,
    closes: FakeCloses,
    before: Before | None,
    wish: dict[str, Any],
    status: int,
    code: str,
    more: dict[str, Any],
) -> None:
    assert await add_microsoft(client) == 1
    if before:
        await before(app, client, closes)
    there = await stored(app)
    shown, asked = await preview(client, 1, **wish), await ask(client, 1, **wish)
    assert (shown.status_code, shown.json()) == (asked.status_code, asked.json())
    refused = asked.json()
    assert len(refused.pop("detail")) > 20
    assert (asked.status_code, refused) == (status, NOTHING_MORE | {"code": code} | more)
    assert await stored(app) == there


async def test_an_unknown_company_and_bad_input(client: AsyncClient) -> None:
    for response in (await preview(client, 7, **WEEK), await ask(client, 7, **WEEK)):
        assert (response.status_code, response.json()["code"]) == (404, "no_company")
    company_id = await add_microsoft(client)
    for wish in ({}, WEEK | {"day": "2027-01-15"}, WEEK | {"level": "0"}, WEEK | {"other": "1"}):
        for response in (
            await preview(client, company_id, **wish),
            await ask(client, company_id, **wish),
        ):
            assert response.status_code == 422
            assert isinstance(response.json()["detail"], list)


@pytest.mark.parametrize("wish", WISHES)
@pytest.mark.parametrize("first_seen", [(DAY_BEFORE, "420"), (LAST_DAY, "419.99")])
async def test_what_has_changed_since_the_preview_is_not_asked(
    client: AsyncClient,
    app: FastAPI,
    closes: FakeCloses,
    wish: dict[str, Any],
    first_seen: tuple[date, str],
) -> None:
    """A new close came in, even one of the same height, or the last one was corrected."""
    company_id = await add_microsoft(client)
    closes.prices.clear()
    closes.put(*first_seen)
    seen = (await preview(client, company_id, **wish)).json()
    closes.put(LAST_DAY, "420")
    refused = await ask(client, company_id, **wish, seen=seen)
    assert (refused.status_code, refused.json()["code"]) == (409, "terms_changed")
    assert await stored(app) == 0
    # Whoever has not looked before gets the question as it is now.
    assert (await ask(client, company_id, **wish)).status_code == 201


async def test_what_was_seen_has_to_be_complete(client: AsyncClient) -> None:
    company_id = await add_microsoft(client)
    seen = (await preview(client, company_id, **WEEK)).json()
    del seen["lock_before"]
    assert (await ask(client, company_id, **WEEK, seen=seen)).status_code == 422


async def test_two_who_ask_the_same_at_once(
    client: AsyncClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    looks = 0

    async def first_sees_nothing(session: AsyncSession, question: PriceQuestion) -> None:
        """As if both had looked before either of them had stored it."""
        nonlocal looks
        looks += 1
        if looks > 2:
            await refuse_the_same(session, question)

    company_id = await add_microsoft(client)
    monkeypatch.setattr("stockme.questions.asking.refuse_the_same", first_sees_nothing)
    answers = await asyncio.gather(*(ask(client, company_id, **WEEK) for _ in range(2)))
    won, lost = sorted(answers, key=lambda answer: answer.status_code)
    assert (won.status_code, lost.status_code) == (201, 409)
    assert (lost.json()["code"], lost.json()["question_id"]) == ("asked_already", won.json()["id"])
    assert len(await listed(client)) == 1


async def test_a_deadline_that_passes_while_somebody_asks(
    client: AsyncClient, app: FastAPI, closes: FakeCloses, monkeypatch: pytest.MonkeyPatch
) -> None:
    *_, long_ago = islice(NEW_YORK.ended_sessions(datetime.now(UTC)), 20)

    async def slow_clock(_: object) -> datetime:
        return NEW_YORK.closing(long_ago) + timedelta(hours=1)

    company_id = await add_microsoft(client)
    closes.prices.clear()
    closes.put(long_ago, "420")
    monkeypatch.setattr("stockme.api.price_questions.database_clock", slow_clock)
    refused = await ask(client, company_id, **WEEK)
    assert (refused.status_code, refused.json()["code"]) == (409, "deadline_passed")
    assert await stored(app) == 0


async def test_the_list_shows_the_first_forecast_and_what_came_of_it(
    client: AsyncClient, app: FastAPI, closes: FakeCloses, fake: ScriptedFake, paid: PaidFake
) -> None:
    question = await ask_price(client, await add_microsoft(client), **WEEK)
    assert (question["forecast"], question["result"]) == (None, None)
    await client.put("/api/budget", json={"limit_usd": "100"})

    async def lock(says: float, model: str, lineup_id: int | None = None) -> dict[str, Any]:
        chances = {"yes": says, "no": 1 - says}
        answer = {"reason": "Because.", "closes_above": chances}
        for provider in (fake, paid):
            provider.answer = lambda *_: json.dumps(answer)
        lineup_id = lineup_id or await add_lineup(client, "judge", model=model)
        return await forecast_price(client, app, question["id"], lineup_id)

    # Fake agents were first, but they step back once a real one has locked.
    made_up = await lock(0.9, "fake:steady")
    [shown] = await listed(client)
    assert shown["state"] == "locked"
    assert shown["forecast"] == {
        "run_id": made_up["id"],
        "version": f"{made_up['lineup_id']}:p2",
        "median": made_up["forecasts"][0]["median"],
        "locked_at": made_up["forecasts"][0]["locked_at"],
        "locked_during_trading": made_up["forecasts"][0]["locked_during_trading"],
        "made_up": True,
        "versions": 1,
        "one_model": "fake:steady",
        "call": None,
    }

    first = await lock(0.3, "openrouter:vendor/one")
    await lock(0.8, "openrouter:vendor/one", first["lineup_id"])  # The same version again.
    await lock(0.7, "openrouter:vendor/two")
    [shown] = await listed(client)
    forecast = shown["forecast"]
    assert (forecast["run_id"], Decimal(forecast["median"])) == (first["id"], Decimal("0.3"))
    assert (forecast["made_up"], forecast["versions"], forecast["call"]) == (False, 2, None)

    await let_the_day_end(app, question["id"])
    day = date.fromisoformat(question["day"])
    for close, answer, call in (("420.0", False, "right"), ("420.01", True, "wrong")):
        closes.put(day, close)
        path = f"/api/price-questions/{question['id']}/recheck"
        said = await client.post(path, json={"reason": "The close was corrected"})
        assert said.status_code == 200, said.text
        [shown] = await listed(client)
        result = shown["result"]
        assert (Decimal(result["close"]), result["answer"]) == (Decimal(close), answer)
        assert (Decimal(result["shares"]), result["currency"]) == (1, "USD")
        assert (shown["forecast"]["run_id"], shown["forecast"]["call"]) == (first["id"], call)
        run = (await client.get(f"/api/runs/{first['id']}")).json()
        assert run["forecasts"][0]["scoring"]["call"] == call
        assert (await client.get(f"/api/price-questions/{question['id']}")).json() == shown


async def test_a_late_forecast_is_not_in_the_list(client: AsyncClient, app: FastAPI) -> None:
    question = await ask_price(client, await add_microsoft(client), **WEEK)
    run = await forecast_price(client, app, question["id"])
    await let_the_day_end(app, question["id"])
    await move_lock(app, run["id"], datetime.now(UTC) + timedelta(hours=1))
    assert (await listed(client))[0]["forecast"] is None


async def test_a_list_shows_one_moment(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A result that is recorded between two of its queries is not half in it."""
    seen: list[str] = []

    async def look(session: AsyncSession, ids: Collection[int]) -> dict[int, Glance]:
        seen.append(str(await session.scalar(text("SHOW transaction_isolation"))))
        return await glance_at(session, ids)

    await ask_price(client, await add_microsoft(client), horizon="week")
    monkeypatch.setattr(price_questions, "glance_at", look)
    assert len(await listed(client)) == 1
    assert seen == ["repeatable read"]


async def test_a_long_list_takes_no_more_queries(
    client: AsyncClient, app: FastAPI, closes: FakeCloses, queries: list[str]
) -> None:
    company_id = await add_microsoft(client)
    lineup_id = await add_lineup(client, "judge")

    for level in ("420", "421", "422", "423"):
        question = await ask_price(client, company_id, **WEEK, level=level)
        await forecast_price(client, app, question["id"], lineup_id)
        await let_the_day_end(app, question["id"])
    closes.put(date.fromisoformat(question["day"]), "421")
    assert await app.state.recorder.record_due() == 4

    for limit in (1, 4):
        queries.clear()
        response = await client.get("/api/price-questions", params={"limit": limit})
        questions = response.json()
        assert (len(questions), len(queries)) == (limit, 4)
    assert [q["result"]["answer"] for q in questions] == [True, False, False, False]
    assert all(q["forecast"]["versions"] == 1 for q in questions)
    assert "market" not in "".join(queries)


async def test_a_forecast_says_whether_it_locked_while_the_share_was_traded(
    client: AsyncClient, app: FastAPI
) -> None:
    question = await ask_price(client, await add_microsoft(client), **WEEK)
    run = await forecast_price(client, app, question["id"])
    for ago, during in ((timedelta(0), False), (timedelta(minutes=2), True)):
        await move_lock(app, run["id"], EVENING - ago)
        [forecast] = (await client.get(f"/api/runs/{run['id']}")).json()["forecasts"]
        assert forecast["locked_during_trading"] is during
        assert (await listed(client))[0]["forecast"]["locked_during_trading"] is during

    report = await start_run(client, await add_event(client), "judge")
    await app.state.runner.wait(report["id"])
    for forecast in (await client.get(f"/api/runs/{report['id']}")).json()["forecasts"]:
        assert "locked_during_trading" not in forecast


async def test_a_german_lock_goes_by_the_hours_of_xetra(
    client: AsyncClient, app: FastAPI, closes: FakeCloses
) -> None:
    xetra = EXCHANGES[Country.DE]
    last_day = next(xetra.ended_sessions(datetime.now(UTC)))
    closes.put(last_day, "42", ticker="SAP", currency="EUR")
    company_id = await add_microsoft(client, name="SAP", ticker="SAP", country="DE")
    question = await ask_price(client, company_id, **WEEK)
    run = await forecast_price(client, app, question["id"])
    # An hour before the opening bell in New York.
    await move_lock(app, run["id"], xetra.opening(last_day) + timedelta(hours=1))
    [forecast] = (await client.get(f"/api/runs/{run['id']}")).json()["forecasts"]
    assert forecast["locked_during_trading"] is True


async def test_markets_say_why_a_day_cannot_be_asked_in_the_same_words(settings: Settings) -> None:
    """The words stand in the description of the API, for the generated types."""
    app = create_app(settings, {})
    async with AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client:
        schemas = (await client.get("/openapi.json")).json()["components"]["schemas"]
    words = schemas["Refusal"]["enum"]
    assert {"asked_already", "terms_changed", "too_far"} <= set(words)
    assert "Refusal" in str(schemas["MarketQuestionOut"]["properties"]["code"])
