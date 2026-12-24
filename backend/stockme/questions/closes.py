"""What price questions need to know about daily prices. Spec 021 collects them.

Its module `closing_prices` fits as it is, there is no class to write:

    app = create_app(closes=closing_prices)
"""

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from stockme.models import Company


class ClosingPrice(Protocol):
    @property
    def day(self) -> date: ...

    @property
    def close(self) -> Decimal:
        """The one on the home exchange as published on that day. A split makes it jump."""

    @property
    def adjusted_close(self) -> Decimal:
        """Recalculated for all splits and dividends since."""

    @property
    def currency(self) -> str: ...

    @property
    def source(self) -> str:
        """Its name, such as "eodhd-prices"."""


class Closes(Protocol):
    """All read the database only. What is missing is not known.

    Whoever stores the close of a day has to renew the adjusted closes of the days before it at
    the same moment, or a split could go unnoticed.
    """

    async def latest_close(self, session: AsyncSession, company: Company) -> ClosingPrice | None:
        """Of the newest day that has ended."""

    async def close_on(
        self, session: AsyncSession, company: Company, day: date
    ) -> ClosingPrice | None:
        """Of exactly this day, and only once it has ended. Never of another day."""

    async def closes_between(
        self, session: AsyncSession, companies: Iterable[int], first: date, last: date
    ) -> Mapping[int, Mapping[date, ClosingPrice]]:
        """All that are known from the first to the last day, by company and day."""


# What one share usually becomes. Two for one, but also one for ten.
_SPLITS = [Decimal(n) for n in (2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 30, 40, 50)]
SPLITS = [Decimal("1.5"), *_SPLITS, *(1 / split for split in _SPLITS)]
ROUNDING = Decimal("0.99")
# Dividends change adjusted closes as well. This much of the price can be paid out besides a
# split, and this much without one, since German companies pay a whole year at once.
BESIDE_A_SPLIT = Decimal("1.09")
DIVIDENDS = Decimal("1.15")
# A move that a split could explain, although the source has not mentioned one.
JUMP = Decimal("1.35")


def shares_since(before: ClosingPrice, after: ClosingPrice) -> Decimal | None:
    """How many shares one share has become by splits between two days: 1 without a split, 2
    after two for one. None if the adjusted closes fit neither a usual split nor dividends."""
    change = (before.close / before.adjusted_close) / (after.close / after.adjusted_close)
    if ROUNDING <= change <= DIVIDENDS:
        return Decimal(1)
    for split in SPLITS:
        if split * ROUNDING <= change <= split * BESIDE_A_SPLIT:
            return split
    return None


def jumped(before: ClosingPrice, after: ClosingPrice) -> bool:
    return not 1 / JUMP < after.close / before.close < JUMP
