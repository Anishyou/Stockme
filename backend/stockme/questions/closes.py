"""What price questions need to know about daily prices. Spec 021 collects them.

Its module `closing_prices` fits as it is, so main.py hands it over. No module that builds
prompts may lead to it.
"""

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from itertools import islice, pairwise
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from stockme.models import Company
from stockme.questions.calendar import Exchange, OutsideCalendar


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


_ONE = Decimal(1)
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
# How many sessions after such a move the source must have sent a close, still without a split.
SETTLED_AFTER = 5


def shares_since(before: ClosingPrice, after: ClosingPrice) -> Decimal | None:
    """How many shares one share has become by splits between two days: 1 without a split, 2
    after two for one. None if the adjusted closes fit neither a usual split nor dividends."""
    change = (before.close / before.adjusted_close) / (after.close / after.adjusted_close)
    # Below 1, the earlier day is too old to be renewed and has missed the dividends since.
    if 1 / DIVIDENDS <= change <= DIVIDENDS:
        return Decimal(1)
    for split in SPLITS:
        if split * ROUNDING <= change <= split * BESIDE_A_SPLIT:
            return split
    return None


def jumped(before: ClosingPrice, after: ClosingPrice, shares: Decimal = _ONE) -> bool:
    """Whether a price moved too much for a day, counted in the shares of the first one. Then the
    adjusted closes do not tell the whole story:

    - A split is missing: the price has halved, but the source has not worked it in yet.
    - A split never happened: the price stood still. The source only renews the last 360 days, so
      with a later split, days before that keep an adjusted close in the old shares.
    """
    return not 1 / JUMP < after.close * shares / before.close < JUMP


def shares_along(
    exchange: Exchange, closes: Iterable[ClosingPrice], newest: date
) -> Decimal | None:
    """Like shares_since, but from close to close, so that each split has to fit the price of its
    own day. The closes are in order, and `newest` is the day of the last one that is known.

    A jump without a split only counts as real some sessions later. If the source were still to
    work a split in, a wrong result would be stored, and nobody would notice.
    """
    total = _ONE
    for before, after in pairwise(closes):
        shares = shares_since(before, after)
        if shares is None:
            return None
        if jumped(before, after, shares) and (
            shares != 1 or not _settled(exchange, after.day, newest)
        ):
            return None
        total *= shares
    return total


def _settled(exchange: Exchange, jump: date, newest: date) -> bool:
    try:
        *_, enough = islice(exchange.sessions_after(jump), SETTLED_AFTER)
    except OutsideCalendar:
        return False
    return newest >= enough
