"""How a share moved up to now, as a document that agents can read and name as a source.

Beside the last close that belongs to a question, it is the only way from stored closing prices to
an agent. Prices of prediction markets never come here. See docs/specs/033-past-prices.md.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from itertools import islice, pairwise
from statistics import stdev

from sqlalchemy.ext.asyncio import AsyncSession

from stockme.closing_prices import ClosingPrice, closes_between, index_closes_between
from stockme.models import HOME_INDEX, Company, Country
from stockme.questions.calendar import EXCHANGES, OutsideCalendar
from stockme.questions.closes import shares_along, shares_since
from stockme.sources.eodhd import symbol_for

log = logging.getLogger(__name__)

# About three months. One more close than moves.
SESSIONS = 64
# So the newest close is never older than the fourth-last session.
MOST_MISSING = 3
SPANS = (5, 21, 63)
# What the closes stand for. The question about the share counts it as paid, without dividends.
INDEX_NOTE = {
    Country.US: "The S&P 500 is counted without dividends as well.",
    Country.DE: "The DAX is different: it adds the dividends of its companies.",
}


@dataclass(frozen=True)
class PastPrices:
    title: str
    url: str
    published_at: datetime
    text: str


async def price_history(session: AsyncSession, company_id: int, now: datetime) -> PastPrices | None:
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
    if len(days) < SESSIONS - MOST_MISSING:
        return None
    closes = [found[day] for day in days]
    if shares_along(exchange, closes, days[-1]) is None:
        log.warning("Company %s: no price history, a split may be missing", company_id)
        return None
    share = _as_paid(closes)

    stored = await index_closes_between(session, country, first, last)
    # Only day by day beside each other, or one of them would be compared over another time.
    whole = all(day in stored for day in days)
    index = [float(stored[day].close) for day in days] if whole else None
    return PastPrices(
        title=f"Closing prices of {company.name} until {days[-1]}",
        url=f"https://eodhd.com/financial-summary/{symbol_for(company)}",
        published_at=exchange.closing(days[-1]).astimezone(UTC),
        text=_write(
            company, days, share, index, later=len(sessions) - 1 - sessions.index(days[-1])
        ),
    )


def _as_paid(closes: Sequence[ClosingPrice]) -> list[float]:
    """In the shares of the first day, so that a split does not show. A dividend does: the share is
    worth less after it, and a question about its price counts that."""
    shares = Decimal(1)
    values = [closes[0].close]
    for before, after in pairwise(closes):
        shares *= shares_since(before, after) or 1  # Never None once shares_along found a way.
        values.append(after.close * shares)
    return [float(value) for value in values]


def _write(
    company: Company,
    days: Sequence[date],
    share: Sequence[float],
    index: Sequence[float] | None,
    *,
    later: int,
) -> str:
    """In percent of the newest close. An amount of money could be taken for one in other shares:
    the level of a question counts in those of the day when it was asked."""
    country = Country(company.country)
    name = " ".join(company.name.replace("|", " ").split())
    columns = [(name, share), *([(HOME_INDEX[country], index)] if index else [])]
    about = [
        f"Daily closing prices on {EXCHANGES[country].name}.",
        f"The close of {days[-1]} counts as 100.",
        "Splits do not show. Dividends are not added back: on the day when the share is first sold "
        "without one, it usually falls by about as much.",
    ]
    if index:
        about.append(INDEX_NOTE[country])
    if later:
        about.append(f"Trading days since then whose close is not known here: {later}.")
    lines = [" ".join(about), ""]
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
