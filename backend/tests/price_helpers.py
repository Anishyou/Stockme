"""Stands in for the daily prices of spec 021, and lets the day of a question end."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.models import Company, Country
from stockme.questions.calendar import EXCHANGES, ONE_DAY
from tests.helpers import add_lineup, document

NEW_YORK = EXCHANGES[Country.US]
LAST_DAY = next(iter(NEW_YORK.ended_sessions(datetime.now(UTC))))


@dataclass(frozen=True)
class Price:
    day: date
    close: Decimal
    adjusted_close: Decimal
    currency: str = "USD"
    source: str = "made-up"


class FakeCloses:
    """Prices by ticker and day. With the functions of the real module."""

    def __init__(self) -> None:
        self.prices: dict[tuple[str, date], Price] = {}

    def put(
        self, day: date, close: str, adjusted: str | None = None, ticker: str = "MSFT", **more: Any
    ) -> None:
        price = Price(day, Decimal(close), Decimal(adjusted or close), **more)
        self.prices[ticker, day] = price

    async def latest_close(self, session: AsyncSession, company: Company) -> Price | None:
        mine = [price for (ticker, _), price in self.prices.items() if ticker == company.ticker]
        return max(mine, key=lambda price: price.day, default=None)

    async def close_on(self, session: AsyncSession, company: Company, day: date) -> Price | None:
        return self.prices.get((company.ticker, day))

    async def closes_between(
        self, session: AsyncSession, companies: Iterable[int], first: date, last: date
    ) -> dict[int, dict[date, Price]]:
        found = {}
        for company_id in companies:
            ticker = (await session.get_one(Company, company_id)).ticker
            found[company_id] = {
                day: price
                for (whose, day), price in self.prices.items()
                if whose == ticker and first <= day <= last
            }
        return found


def every_day_one_percent(last: date, close: float, days: int = 80) -> dict[date, str]:
    """Closes that go up and down by turns until the last one, so the daily move is known."""
    before = [last - n * ONE_DAY for n in range(3 * days) if NEW_YORK.trades_on(last - n * ONE_DAY)]
    return {day: f"{close / 1.01 ** (n % 2):.4f}" for n, day in enumerate(before[:days])}


async def add_microsoft(client: AsyncClient, **changes: Any) -> int:
    company = {"name": "Microsoft", "ticker": "MSFT", "country": "US", **changes}
    company_id: int = (await client.post("/api/companies", json=company)).json()["id"]
    return company_id


async def ask_price(client: AsyncClient, company_id: int, **body: Any) -> dict[str, Any]:
    response = await client.post(f"/api/companies/{company_id}/price-questions", json=body)
    assert response.status_code == 201, response.text
    question: dict[str, Any] = response.json()
    return question


async def forecast_price(
    client: AsyncClient, app: FastAPI, question_id: int, lineup_id: int | None = None
) -> dict[str, Any]:
    lineup_id = lineup_id or await add_lineup(client, "news", "judge", "judge", "judge")
    body = {"lineup_id": lineup_id, "documents": [document()], "confirm_unscored": True}
    response = await client.post(f"/api/price-questions/{question_id}/runs", json=body)
    assert response.status_code == 202, response.text
    await app.state.runner.wait(response.json()["id"])
    run: dict[str, Any] = (await client.get(f"/api/runs/{response.json()['id']}")).json()
    return run


async def let_the_day_end(app: FastAPI, question_id: int, lock_ago: float = 0) -> None:
    """No request and no other SQL can move a question. A test has to switch the trigger off.

    `lock_ago` is in seconds. Below zero, the deadline is still ahead, and the day ends with it.
    """
    switch = "ALTER TABLE price_questions {} TRIGGER price_questions_never_change"
    async with app.state.sessions.begin() as session:
        # The day itself stays where it is, so it ends before it has begun.
        await session.execute(
            text("ALTER TABLE price_questions DROP CONSTRAINT IF EXISTS ck_price_questions_close")
        )
        await session.execute(text(switch.format("DISABLE")))
        await session.execute(
            text(
                "UPDATE price_questions SET lock_before = m - interval '10 microseconds', "
                "closes_at = greatest(m, now()) "
                "FROM (SELECT now() - make_interval(secs => :ago) AS m) AS moment WHERE id = :id"
            ),
            {"id": question_id, "ago": lock_ago},
        )
        await session.execute(text(switch.format("ENABLE ALWAYS")))


async def move_lock(app: FastAPI, run_id: int, locked_at: datetime) -> None:
    """Tests run at any time of the day, but what a forecast could know depends on it."""
    switch = "ALTER TABLE forecasts {} TRIGGER forecasts_never_change"
    async with app.state.sessions.begin() as session:
        await session.execute(text(switch.format("DISABLE")))
        await session.execute(
            text("UPDATE forecasts SET locked_at = :at WHERE run_id = :id"),
            {"at": locked_at, "id": run_id},
        )
        await session.execute(text(switch.format("ENABLE ALWAYS")))
