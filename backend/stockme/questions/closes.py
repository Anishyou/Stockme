"""What price questions need to know about daily prices. Spec 021 collects them.

A module with these three functions is enough, there is no class to write:

    from stockme.prices import closes
    app = create_app(closes=closes)
"""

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
        """The official one on the home exchange, as published on that day. Not adjusted
        for later splits or dividends."""

    @property
    def currency(self) -> str: ...

    @property
    def source(self) -> str:
        """Its name, such as "eodhd"."""


class Closes(Protocol):
    """All three read the database only. None means "not known", never "zero"."""

    async def latest_close(self, session: AsyncSession, company: Company) -> ClosingPrice | None:
        """Of the newest day that has ended."""

    async def close_on(
        self, session: AsyncSession, company: Company, day: date
    ) -> ClosingPrice | None:
        """Of exactly this day, and only once it has ended. Never of another day."""

    async def shares_since(
        self, session: AsyncSession, company: Company, after: date, until: date
    ) -> Decimal | None:
        """How many shares one share has become by splits that took effect after the first day
        and up to the last one: 1 without a split, 2 after two for one, 0.1 after one for ten.
        None if nobody has looked for splits up to that day."""
