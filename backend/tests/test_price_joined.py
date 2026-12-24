"""From asking to the result and the baseline through the real tables of daily prices."""

from collections.abc import AsyncIterator
from datetime import date, timedelta
from decimal import Decimal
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


async def store(app: FastAPI, company_id: int, prices: dict[date, tuple[str, str]]) -> None:
    """As the source of 021 does: whatever it says anew is another row."""
    async with app.state.sessions.begin() as session:
        session.add_all(
            DailyPrice(
                company_id=company_id,
                source="eodhd-prices",
                trading_day=day,
                close=Decimal(close),
                adjusted_close=Decimal(adjusted),
                currency="USD",
            )
            for day, (close, adjusted) in prices.items()
        )


async def results(client: AsyncClient, question: dict[str, Any]) -> list[dict[str, Any]]:
    path = f"/api/price-questions/{question['id']}/results"
    found: list[dict[str, Any]] = (await client.get(path)).json()
    return found


def test_the_app_that_is_served_reads_the_stored_prices() -> None:
    assert served_app.state.closes is closing_prices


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
