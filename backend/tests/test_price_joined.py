"""From asking to the result and the baseline through the real tables of daily prices."""

from collections.abc import AsyncIterator
from datetime import date, timedelta
from decimal import Decimal
from itertools import islice
from math import log, sqrt
from statistics import NormalDist
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, text

from stockme import closing_prices
from stockme.closing_prices import DailyPrice
from stockme.config import Settings
from stockme.main import app as served_app
from stockme.main import create_app
from stockme.models import Company
from stockme.questions.calendar import ONE_DAY
from stockme.sources.allowance import something_ahead
from tests.helpers import ScriptedFake
from tests.price_helpers import (
    LAST_DAY,
    NEW_YORK,
    add_microsoft,
    ask_price,
    every_day_one_percent,
    forecast_price,
    let_the_day_end,
    move_lock,
)


@pytest.fixture
async def app(settings: Settings, fake: ScriptedFake) -> AsyncIterator[FastAPI]:
    app = create_app(settings, {"fake": fake}, closes=closing_prices)
    async with app.router.lifespan_context(app):
        await app.state.recorder.close()
        yield app


async def store(
    app: FastAPI, company_id: int, prices: dict[date, tuple[str, str]], currency: str = "USD"
) -> None:
    """As the source of 021 does: whatever it says anew is another row."""
    async with app.state.sessions.begin() as session:
        session.add_all(
            DailyPrice(
                company_id=company_id,
                source="eodhd-prices",
                trading_day=day,
                close=Decimal(close),
                adjusted_close=Decimal(adjusted),
                currency=currency,
            )
            for day, (close, adjusted) in prices.items()
        )


async def results(client: AsyncClient, question: dict[str, Any]) -> list[dict[str, Any]]:
    path = f"/api/price-questions/{question['id']}/results"
    found: list[dict[str, Any]] = (await client.get(path)).json()
    return found


def test_the_app_that_is_served_reads_the_stored_prices() -> None:
    assert served_app.state.closes is closing_prices


async def test_the_list_of_companies_knows_which_share_can_be_asked_about(
    app: FastAPI, client: AsyncClient
) -> None:
    company_id = await add_microsoft(client)
    path = f"/api/companies/{company_id}/price-questions/preview"

    async def can_ask() -> bool:
        [company] = (await client.get("/api/companies")).json()
        listed: bool = company["can_ask_share"]
        # The same as the answer for this one company, which looks at the prices more closely.
        response = await client.get(path, params={"horizon": "week"})
        assert response.status_code == (200 if listed else 409), response.text
        reply = await client.post("/api/chat", json={"message": "Microsoft in a month"})
        assert ("closing price" in reply.json()["changed"]) is not listed
        return listed

    assert not await can_ask()
    *_, stale, before, newest = NEW_YORK.sessions(LAST_DAY - timedelta(days=9), LAST_DAY)
    assert newest == LAST_DAY
    await store(app, company_id, {stale: ("420", "420")})
    assert not await can_ask()
    await store(app, company_id, {before: ("420", "420")})
    assert await can_ask()
    # Only the last one counts, also if a question could start from the one before.
    await store(app, company_id, {newest: ("390", "390")}, currency="EUR")
    assert not await can_ask()
    await store(app, company_id, {newest: ("420", "420")})
    assert await can_ask()
    unfinished = next(NEW_YORK.sessions_after(LAST_DAY + ONE_DAY))
    await store(app, company_id, {unfinished: ("421", "421")})
    assert not await can_ask()


async def test_from_a_question_to_its_result_and_baseline_across_a_split(
    app: FastAPI, client: AsyncClient
) -> None:
    company_id = await add_microsoft(client)
    # The close of the newest session is late, so it is asked from the one before.
    *_, asked = NEW_YORK.sessions(LAST_DAY - timedelta(days=9), LAST_DAY - ONE_DAY)
    history = every_day_one_percent(asked, 420)
    await store(app, company_id, {day: (close, close) for day, close in history.items()})
    question = await ask_price(client, company_id, horizon="week")
    assert (question["level"], question["last_close_day"]) == ("420.0000", asked.isoformat())
    run = await forecast_price(client, app, question["id"])
    await let_the_day_end(app, question["id"])
    assert await app.state.recorder.record_due() == 0  # There is no close yet.

    # Two for one on that newest session. With it, the source halves all adjusted closes before.
    # The forecast is locked in the evening of that day.
    day = date.fromisoformat(question["day"])
    halved = {day: (close, str(Decimal(close) / 2)) for day, close in history.items()}
    await store(app, company_id, halved | {LAST_DAY: ("212.1", "212.1")})
    await move_lock(app, run["id"], NEW_YORK.closing(LAST_DAY) + timedelta(minutes=1))
    await store(app, company_id, {day: ("210.5", "210.5")})
    assert await app.state.recorder.record_due() == 1
    [result] = await results(client, question)
    assert (result["close"], Decimal(result["shares"])) == ("210.5000", 2)
    assert result["source"] == "eodhd-prices"

    params = {"question": "closes_above", "horizon": "week"}
    board = (await client.get("/api/lab/scoreboard", params=params)).json()
    [row] = board["versions"]
    # 421 in the shares of the question is a yes. At the lock, the share stood at 424.2, one
    # percent above the level, and four sessions were left.
    assert (row["events"], row["without_base_rate"]) == (
        1,
        {"during_trading": 0, "closes_missing": 0},
    )
    chance = NormalDist().cdf(log(1.01) / (log(1.01) * sqrt(4)))
    assert row["base_rate"]["mean_brier"] == pytest.approx((1 - chance) ** 2, abs=1e-4)


async def test_a_real_fall_before_the_lock_has_a_result_and_a_baseline_a_week_later(
    app: FastAPI, client: AsyncClient
) -> None:
    company_id = await add_microsoft(client)
    *_, asked = NEW_YORK.sessions(LAST_DAY - timedelta(days=9), LAST_DAY - ONE_DAY)
    history = every_day_one_percent(asked, 420)
    await store(app, company_id, {day: (close, close) for day, close in history.items()})
    question = await ask_price(client, company_id, horizon="week")
    run = await forecast_price(client, app, question["id"])
    await let_the_day_end(app, question["id"])
    await move_lock(app, run["id"], NEW_YORK.closing(LAST_DAY) + timedelta(minutes=1))
    day = date.fromisoformat(question["day"])
    await store(app, company_id, {LAST_DAY: ("212", "212"), day: ("213", "213")})
    assert await app.state.recorder.record_due() == 0

    # The fifth session after the fall comes after the day asked about.
    *_, fifth = islice(NEW_YORK.sessions_after(LAST_DAY), 5)
    assert fifth > day
    await store(app, company_id, {fifth: ("214", "214")})
    assert await app.state.recorder.record_due() == 1
    params = {"question": "closes_above", "horizon": "week"}
    [row] = (await client.get("/api/lab/scoreboard", params=params)).json()["versions"]
    assert row["without_base_rate"] == {"during_trading": 0, "closes_missing": 0}
    assert row["base_rate"]["mean_brier"] == pytest.approx(0, abs=1e-3)


async def test_a_split_a_year_later_does_not_turn_a_result(
    app: FastAPI, client: AsyncClient
) -> None:
    """The source renews 360 days: still the day asked about, but no longer the last close."""
    company_id = await add_microsoft(client)
    await store(app, company_id, {LAST_DAY: ("420", "420")})
    question = await ask_price(client, company_id, horizon="week")
    run = await forecast_price(client, app, question["id"])
    await let_the_day_end(app, question["id"])
    day = date.fromisoformat(question["day"])
    await store(app, company_id, {day: ("421", "421")})
    assert await app.state.recorder.record_due() == 1

    async def answer() -> bool | None:
        shown = (await client.get(f"/api/runs/{run['id']}")).json()
        said: bool | None = shown["forecasts"][0]["scoring"]["answer"]
        return said

    assert await answer() is True
    # Two for one, months after both days. Many closes follow, and still nobody can tell.
    *_, later = islice(NEW_YORK.sessions_after(day), 9)
    await store(app, company_id, {day: ("421", "210.5"), later: ("211", "211")})
    path = f"/api/price-questions/{question['id']}/recheck"
    checked = (await client.post(path, json={"reason": "Once more"})).json()
    assert (checked["outcome"], checked["result"]["number"]) == ("splits_unknown", 1)
    assert "no longer renewed" in checked["note"]
    assert len(await results(client, question)) == 1
    assert await answer() is True


async def test_a_real_split_counts_however_much_the_price_rises_around_it(
    app: FastAPI, client: AsyncClient
) -> None:
    """Each day for itself is ordinary, so nothing looks like a split that never happened."""
    company_id = await add_microsoft(client)
    await store(app, company_id, {LAST_DAY: ("420", "210")})
    question = await ask_price(client, company_id, horizon="week")
    await let_the_day_end(app, question["id"])
    *days, last = NEW_YORK.sessions(LAST_DAY + ONE_DAY, date.fromisoformat(question["day"]))
    rising = {days[0]: ("500", "250"), days[1]: ("300", "300"), days[2]: ("360", "360")}
    await store(app, company_id, {**rising, last: ("400", "400")})
    assert await app.state.recorder.record_due() == 1
    [result] = await results(client, question)
    assert (result["close"], Decimal(result["shares"])) == ("400.0000", 2)


async def test_news_come_first_only_while_a_forecast_can_still_lock(
    app: FastAPI, client: AsyncClient
) -> None:
    """After the deadline nobody needs them, although the day asked about is still to come."""
    company_id = await add_microsoft(client)
    await store(app, company_id, {LAST_DAY: ("420", "420")})
    question = await ask_price(client, company_id, horizon="week")
    await let_the_day_end(app, question["id"])
    switch = "ALTER TABLE price_questions {} TRIGGER price_questions_never_change"
    async with app.state.sessions.begin() as session:
        await session.execute(text(switch.format("DISABLE")))
        await session.execute(
            text("UPDATE price_questions SET closes_at = now() + interval '3 days'")
        )
        await session.execute(text(switch.format("ENABLE ALWAYS")))
        ahead = select(Company.id).where(something_ahead())
        assert list(await session.scalars(ahead)) == []


async def test_a_question_brings_the_news_of_its_company_forward(
    app: FastAPI, client: AsyncClient
) -> None:
    company_id = await add_microsoft(client)
    await store(app, company_id, {LAST_DAY: ("420", "420")})

    async def first_in_line() -> list[int]:
        async with app.state.sessions() as session:
            return list(await session.scalars(select(Company.id).where(something_ahead())))

    assert await first_in_line() == []
    question = await ask_price(client, company_id, horizon="week")
    assert await first_in_line() == [company_id]
    await let_the_day_end(app, question["id"])
    assert await first_in_line() == []


async def test_only_the_newest_row_of_each_day_and_company_counts(
    app: FastAPI, client: AsyncClient
) -> None:
    first = await add_microsoft(client)
    second = await add_microsoft(client, name="Apple", ticker="AAPL")
    before = LAST_DAY - ONE_DAY
    await store(app, first, {before: ("1", "1"), LAST_DAY: ("2", "2")})
    await store(app, second, {LAST_DAY: ("5", "5")})
    await store(app, first, {LAST_DAY: ("3", "2.5")})
    async with app.state.sessions() as session:
        found = await closing_prices.closes_between(session, [first, second], before, LAST_DAY)
        closes = {i: {day: p.close for day, p in days.items()} for i, days in found.items()}
        assert closes == {first: {before: 1, LAST_DAY: 3}, second: {LAST_DAY: 5}}
        only = await closing_prices.closes_between(session, [first], LAST_DAY, LAST_DAY)
        assert list(only) == [first]
        assert list(only[first]) == [LAST_DAY]
        assert await closing_prices.closes_between(session, [], before, LAST_DAY) == {}


async def test_a_run_never_reads_stored_prices(app: FastAPI, client: AsyncClient) -> None:
    """A close that arrives between the question and the run reaches no prompt."""
    company_id = await add_microsoft(client)
    await store(app, company_id, {LAST_DAY: ("420", "420")})
    question = await ask_price(client, company_id, horizon="month")
    await store(app, company_id, {LAST_DAY + ONE_DAY: ("777.77", "777.77")})
    run = await forecast_price(client, app, question["id"])
    async with app.state.sessions() as session:
        rows = await session.execute(text("SELECT statement FROM forecasts"))
        assert "777.77" not in rows.scalar_one()
    assert run["status"] == "done"
    assert not [p for p in app.state.runner.tools.providers["fake"].prompts if "777" in str(p)]
