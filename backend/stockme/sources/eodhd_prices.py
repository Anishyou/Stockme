"""Daily closing prices from EODHD, of companies and of their home indices.

They go to a table of their own. What agents see of them is in docs/specs/033-past-prices.md.
"""

import asyncio
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Self

from sqlalchemy import ColumnElement, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.closing_prices import DailyPrice
from stockme.config import Settings
from stockme.db import SessionFactory
from stockme.models import HOME_INDEX, Company, Country
from stockme.sources.allowance import NOTHING_TODAY, Share, Subject
from stockme.sources.base import Allowance, RoundOverError, Source
from stockme.sources.client import Http, Site, SourceError
from stockme.sources.eodhd import HOST, MARKETS, NEEDS, open_site, price_share, symbol_for

log = logging.getLogger(__name__)

# The free plan goes back one year. Always all of it: it costs the same, and each split or
# dividend changes the adjusted closes of all days before it.
BACK = timedelta(days=360)
CALLS = 1  # For one request, however many days it covers.
MOST = 10**9


@dataclass(frozen=True)
class Close:
    day: date
    close: Decimal
    adjusted_close: Decimal


class EodhdPrices(Source):
    name = "eodhd-prices"
    needs = NEEDS
    countries = frozenset(MARKETS)
    daily = True
    without_event = True

    def __init__(self, site: Site, share: Share) -> None:
        self._site = site
        self._share = share
        self._index_turn = asyncio.Lock()

    @classmethod
    def from_settings(cls, settings: Settings, http: Http) -> Self | None:
        site = open_site(settings, http)
        return cls(site, price_share(settings)) if site else None

    async def collect(self, company: Company, sessions: SessionFactory) -> int:
        """What was asked today already is not asked again: it costs a call and says the same.

        The home index comes along if it waits at least as long as the company. In the daily
        collection it has had its turn by then, see start_round().
        """
        country = Country(company.country)
        index = MARKETS[country].index
        new = 0
        problem = None
        async with self._index_turn:
            async with sessions() as session:
                past = await self._share.past(session)
                # The last call is for the company, which somebody asked for.
                has_room = await self._share.left(session) >= 2 * CALLS
            line = past.line([index, company.id])
            if line[:1] == [index] and (has_room or company.id not in line):
                try:
                    new += await self._fetch(sessions, country, None)
                except RoundOverError:
                    raise
                except SourceError as error:
                    problem = error
        if company.id in line:
            new += await self._fetch(sessions, country, company)
        elif company.id in past.refused:
            raise SourceError(NOTHING_TODAY)
        elif index in past.refused:
            # Not said with a company that got its prices just now, or none would count as
            # collected on a plan without indices.
            problem = SourceError(NOTHING_TODAY)
        if problem:
            # Said only now, so that the company does not go without because of its index.
            raise SourceError(
                f"Only the prices of the {HOME_INDEX[country]} are missing: {problem}"
            )
        return new

    async def start_round(self, missing: Sequence[Company], sessions: SessionFactory) -> None:
        """Asks for the indices whose turn it is, each once in a round."""
        now, _ = await self._divide(missing, sessions)
        for country, market in MARKETS.items():
            if market.index in now:
                try:
                    async with self._index_turn:
                        async with sessions() as session:
                            past = await self._share.past(session)
                        # "Collect now" may have brought it since then.
                        if market.index not in past.settled:
                            await self._fetch(sessions, country, None)
                except RoundOverError:
                    raise
                except SourceError as problem:
                    log.warning("%s, %s: %s", self.name, HOME_INDEX[country], problem)

    async def next_up(
        self, missing: Sequence[Company], sessions: SessionFactory
    ) -> Sequence[Company]:
        now, _ = await self._divide(missing, sessions)
        companies = {company.id: company for company in missing}
        return [companies[subject] for subject in now if isinstance(subject, int)]

    async def allowance(self, missing: Sequence[Company], sessions: SessionFactory) -> Allowance:
        _, later = await self._divide(missing, sessions)
        names: dict[Subject, str] = {company.id: company.name for company in missing}
        names |= {market.index: HOME_INDEX[country] for country, market in MARKETS.items()}
        async with sessions() as session:
            spent = await self._share.spent(session)
        return Allowance(
            self._share.calls_per_day, spent, CALLS, [names[subject] for subject in later]
        )

    async def _divide(
        self, missing: Sequence[Company], sessions: SessionFactory
    ) -> tuple[Sequence[Subject], Sequence[Subject]]:
        """Who fits into what is left today, and who has to wait. One line for companies and
        indices, in which only the wait counts."""
        async with sessions() as session:
            # Also for a country whose companies are all done, in case its index failed.
            countries = set(await session.scalars(select(Company.country).distinct()))
            indices = [market.index for country, market in MARKETS.items() if country in countries]
            line = (await self._share.past(session)).line(
                [*indices, *(company.id for company in missing)]
            )
            left = await self._share.left(session) // CALLS
        return line[:left], line[left:]

    async def _fetch(
        self, sessions: SessionFactory, country: Country, company: Company | None
    ) -> int:
        """For the home index if there is no company. Returns the number of new rows."""
        market = MARKETS[country]
        symbol = symbol_for(company) if company else market.index
        last = market.last_finished_day(datetime.now(UTC))
        first = last - BACK
        async with self._share.request(sessions, symbol, company, CALLS):
            answer = await self._site.json(
                f"https://{HOST}/api/eod/{symbol}",
                {"from": first.isoformat(), "to": last.isoformat(), "fmt": "json"},
            )
            closes = read_answer(answer, first, last, is_index=company is None)
            # Still inside, so that what could not be stored is asked for again.
            async with sessions.begin() as session:
                return await _keep(session, closes, country, company)


def read_answer(answer: Any, first: date, last: date, *, is_index: bool) -> list[Close]:
    """The closes of the days asked for. Raises SourceError if there is none."""
    if not isinstance(answer, list):
        raise SourceError(f"{HOST} sent something other than a list of prices", 200)
    closes: dict[date, Close] = {}
    unusable = idle = 0
    for item in answer:
        try:
            close = _read(item)
        except ValueError:
            unusable += 1
            continue
        if _had_no_trading(item, is_index):
            idle += 1
        elif first <= close.day <= last:  # A day that is not over has no close yet.
            closes[close.day] = close
    if unusable or idle:
        log.warning(
            "%s: %d days, of which left out: %d not usable, %d without trading",
            *(EodhdPrices.name, len(answer), unusable, idle),
        )
    if not closes:
        # A whole year without a price is a wrong symbol or a new format, not a holiday.
        raise SourceError(f"{HOST} sent no usable price for the past year", 200)
    return [closes[day] for day in sorted(closes)]


def _read(item: Any) -> Close:
    if not isinstance(item, dict):
        raise ValueError("item")
    written = item.get("date")
    if not isinstance(written, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", written):
        raise ValueError("date")
    return Close(
        date.fromisoformat(written), _number(item.get("close")), _number(item.get("adjusted_close"))
    )


def _number(value: object) -> Decimal:
    # Written this way round, the check also refuses NaN, which Python reads from JSON.
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 < value < MOST:
        raise ValueError("number")
    return Decimal(str(value))  # The digits as they were written, not the nearest float.


def _had_no_trading(item: dict[str, Any], is_index: bool) -> bool:
    """EODHD fills some holidays with the price of the day before and a volume of 0.

    That would pass a neighbour's value off as the close of this day. An index can have no
    volume on a normal day, so there it only counts if the price stood still as well.
    """
    if item.get("volume"):
        return False
    return not is_index or item.get("open") == item.get("high") == item.get("low") == item["close"]


async def _keep(
    session: AsyncSession, closes: list[Close], country: Country, company: Company | None
) -> int:
    """Adds the days that are new, and those with a changed value beside the old one."""
    d = DailyPrice
    owner: dict[str, Any] = (
        {"company_id": company.id} if company else {"index_name": HOME_INDEX[country]}
    )
    mine: ColumnElement[bool] = (
        d.company_id == company.id if company else d.index_name == HOME_INDEX[country]
    )
    stored = await session.execute(
        select(d.trading_day, d.close, d.adjusted_close)
        .ext(distinct_on(d.trading_day))
        .where(mine, d.source == EodhdPrices.name)
        .order_by(d.trading_day, d.number.desc())
    )
    known = {Close(*row) for row in stored}
    rows = [
        {
            **owner,
            "source": EodhdPrices.name,
            "trading_day": close.day,
            "close": close.close,
            "adjusted_close": close.adjusted_close,
            "currency": MARKETS[country].currency,
        }
        for close in closes
        if close not in known
    ]
    if not rows:
        return 0
    added = await session.scalars(insert(d).values(rows).on_conflict_do_nothing().returning(d.id))
    return len(added.all())
