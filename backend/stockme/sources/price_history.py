"""How a share moved up to now, as a document that agents can read and name as a source.

It is the only way from the stored closing prices to an agent. Prices of prediction markets
never come here. See docs/specs/033-past-prices.md.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from itertools import islice, pairwise
from statistics import stdev

from sqlalchemy.ext.asyncio import AsyncSession

from stockme.closing_prices import closes_between, index_closes_between
from stockme.models import HOME_INDEX, Company, Country
from stockme.questions.calendar import EXCHANGES, OutsideCalendar
from stockme.questions.closes import shares_along
from stockme.sources.eodhd import symbol_for

log = logging.getLogger(__name__)

# About three months. One more close than moves.
SESSIONS = 64
MOST_MISSING = 3
SPANS = (5, 21, 63)
# With nothing newer than this many sessions, it would say little about today.
OLDEST = 5


@dataclass(frozen=True)
class PriceHistory:
    title: str
    url: str
    published_at: datetime
    text: str


async def price_history(
    session: AsyncSession, company_id: int, now: datetime
) -> PriceHistory | None:
    """None if too few closes are stored, or if a split may be missing in them."""
    company = await session.get_one(Company, company_id)
    country = Country(company.country)
    exchange = EXCHANGES[country]
    try:
        sessions = list(islice(exchange.ended_sessions(now), SESSIONS))[::-1]
    except OutsideCalendar:
        return None
    first, last = sessions[0], sessions[-1]
    found = (await closes_between(session, [company_id], first, last)).get(company_id, {})
    days = [day for day in sessions if day in found]
    if len(days) < SESSIONS - MOST_MISSING or days[-1] < sessions[-OLDEST]:
        return None
    closes = [found[day] for day in days]
    if shares_along(exchange, closes, days[-1]) is None:
        log.warning("Company %s: no price history, a split may be missing", company_id)
        return None
    share = [float(close.adjusted_close) for close in closes]

    stored = await index_closes_between(session, country, first, last)
    # Only day by day beside each other, or one of them would be compared over another time.
    whole = all(day in stored for day in days)
    index = [float(stored[day].adjusted_close) for day in days] if whole else None
    return PriceHistory(
        title=f"How the share of {company.name} moved up to {days[-1]}",
        url=f"https://eodhd.com/financial-summary/{symbol_for(company)}",
        published_at=exchange.closing(days[-1]).astimezone(UTC),
        text=_write(company, exchange.name, HOME_INDEX[country], days, share, index),
    )


def _write(
    company: Company,
    exchange: str,
    index_name: str,
    days: Sequence[date],
    share: Sequence[float],
    index: Sequence[float] | None,
) -> str:
    """In percent of the newest close. An amount of money could be taken for one in other shares:
    the level of a question counts in those of the day when it was asked."""
    columns = [(company.name, share), *([(index_name, index)] if index else [])]
    lines = [
        f"Daily closing prices on {exchange}. The close of {days[-1]} counts as 100. Splits and "
        "dividends are already worked in.",
        "",
    ]
    for span in SPANS:
        if span < len(days):
            said = ", ".join(
                f"{name} {values[-1] / values[-1 - span] - 1:+.1%}" for name, values in columns
            )
            lines.append(f"Change over the last {span} closes: {said}")
    said = ", ".join(
        f"{name} {stdev(b / a - 1 for a, b in pairwise(values)):.1%}" for name, values in columns
    )
    lines += [
        f"Usual move from one close to the next (standard deviation): {said}",
        "",
        " | ".join(["Day", *(name for name, _ in columns)]),
    ]
    for number, day in enumerate(days):
        row = (f"{100 * values[number] / values[-1]:.1f}" for _, values in columns)
        lines.append(" | ".join([str(day), *row]))
    return "\n".join(lines)
