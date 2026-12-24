"""Daily closing prices of companies and of their home indices, as a source delivered them.

They are for questions about prices and for results. Agents see two things only: the last close
that is stored with a question, and the document that sources/price_history.py writes. See
docs/specs/021-eodhd.md and 033-past-prices.md.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ColumnElement,
    DateTime,
    FetchedValue,
    ForeignKey,
    Identity,
    Numeric,
    String,
    UniqueConstraint,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from stockme.db import Base
from stockme.models import HOME_INDEX, Company, Country


class DailyPrice(Base):
    """What a source said about one trading day. Triggers refuse any change.

    If it says something else later, that is another row with the next number, and the
    highest number counts.
    """

    __tablename__ = "daily_prices"
    __table_args__ = (
        UniqueConstraint(
            *("company_id", "index_name", "source", "trading_day", "number"),
            name="uq_daily_prices_number",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint("num_nonnulls(company_id, index_name) = 1", name="owner"),
        # For Postgres, NaN and Infinity are larger than any number.
        CheckConstraint(
            "close > 0 AND close < 'Infinity' "
            "AND adjusted_close > 0 AND adjusted_close < 'Infinity'",
            name="numbers",
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"))
    index_name: Mapped[str | None] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(40))
    trading_day: Mapped[date]
    # Set by a trigger, like the time of the fetch.
    number: Mapped[int] = mapped_column(server_default=FetchedValue())
    close: Mapped[Decimal] = mapped_column(Numeric)
    adjusted_close: Mapped[Decimal] = mapped_column(Numeric)
    currency: Mapped[str] = mapped_column(String(3))
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


@dataclass(frozen=True)
class ClosingPrice:
    day: date
    # What was paid on that day. A split makes it jump.
    close: Decimal
    # Recalculated for later splits and dividends, so it changes with each of them.
    adjusted_close: Decimal
    currency: str
    source: str
    fetched_at: datetime


async def close_on(session: AsyncSession, company: Company, day: date) -> ClosingPrice | None:
    """The close of exactly this day. None if it is not there: no trading or not fetched yet."""
    return await _newest(
        session, DailyPrice.company_id == company.id, DailyPrice.trading_day == day
    )


async def latest_close(session: AsyncSession, company: Company) -> ClosingPrice | None:
    """The close of the last trading day that is stored. Look at `day` for how old it is."""
    return await _newest(session, DailyPrice.company_id == company.id)


async def closes_between(
    session: AsyncSession, companies: Iterable[int], first: date, last: date
) -> dict[int, dict[date, ClosingPrice]]:
    """All that are stored from the first to the last day, by the id of the company and by day."""
    rows = await session.scalars(
        select(DailyPrice)
        .where(DailyPrice.company_id.in_(companies), DailyPrice.trading_day.between(first, last))
        .ext(distinct_on(DailyPrice.company_id, DailyPrice.trading_day))
        .order_by(DailyPrice.company_id, DailyPrice.trading_day, DailyPrice.id.desc())
    )
    found: defaultdict[int, dict[date, ClosingPrice]] = defaultdict(dict)
    for row in rows:
        if row.company_id is not None:
            found[row.company_id][row.trading_day] = _as_stored(row)
    return found


async def index_close_on(session: AsyncSession, country: Country, day: date) -> ClosingPrice | None:
    """Like close_on, for the home index of this country."""
    return await _newest(
        session, DailyPrice.index_name == HOME_INDEX[country], DailyPrice.trading_day == day
    )


async def index_closes_between(
    session: AsyncSession, country: Country, first: date, last: date
) -> dict[date, ClosingPrice]:
    """Like closes_between, for the home index of this country."""
    rows = await session.scalars(
        select(DailyPrice)
        .where(
            DailyPrice.index_name == HOME_INDEX[country],
            DailyPrice.trading_day.between(first, last),
        )
        .ext(distinct_on(DailyPrice.trading_day))
        .order_by(DailyPrice.trading_day, DailyPrice.id.desc())
    )
    return {row.trading_day: _as_stored(row) for row in rows}


async def _newest(session: AsyncSession, *which: ColumnElement[bool]) -> ClosingPrice | None:
    row = await session.scalar(
        select(DailyPrice)
        .where(*which)
        .order_by(DailyPrice.trading_day.desc(), DailyPrice.id.desc())
        .limit(1)
    )
    return _as_stored(row) if row else None


def _as_stored(row: DailyPrice) -> ClosingPrice:
    return ClosingPrice(
        day=row.trading_day,
        close=row.close,
        adjusted_close=row.adjusted_close,
        currency=row.currency,
        source=row.source,
        fetched_at=row.fetched_at,
    )
