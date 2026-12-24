"""Which companies can be asked about right now, for all of them in one look."""

from collections.abc import Iterable
from datetime import date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from stockme.models import Company
from stockme.questions.asking import check_close
from stockme.questions.calendar import EXCHANGES
from stockme.questions.closes import Closes
from stockme.questions.terms import CannotAsk, oldest_fresh


async def companies_ready(
    session: AsyncSession, closes: Closes | None, companies: Iterable[Company], now: datetime
) -> set[int]:
    """The ids of those whose last close is one that a question can start from. asking.py decides
    that, as for a single company. Without a source of prices there are none."""
    companies = list(companies)
    ready: set[int] = set()
    if closes is None:
        return ready
    for country, exchange in EXCHANGES.items():
        here = {company.id: company for company in companies if company.country == country}
        if not here:
            continue
        try:
            oldest = oldest_fresh(exchange, now)
        except CannotAsk:
            continue
        # Without an end, because the last one that is stored counts, whatever its day.
        found = await closes.closes_between(session, here, oldest, date.max)
        for company_id, by_day in found.items():
            try:
                check_close(here[company_id], by_day[max(by_day)] if by_day else None, now)
            except CannotAsk:
                continue
            ready.add(company_id)
    return ready
