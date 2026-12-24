"""When the calendar source last said that a report came earlier than its event says.

Then a forecast may have locked when the numbers were out already. Nothing is moved here: the
owner decides, see docs/specs/032-paid-runs.md.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.selectable import LateralFromClause

from stockme.models import Country, EarningsEvent
from stockme.sources.finnhub_earnings import report_time, same_report
from stockme.sources.models import EstimateSnapshot


@dataclass(frozen=True, slots=True)
class Line:
    """The newest one about the period of an event."""

    source: str
    report_date: date
    hour: str | None
    eps_actual: Decimal | None
    taken_at: datetime


@dataclass(frozen=True, slots=True)
class EarlierReport:
    source: str
    report_date: date
    hour: str | None  # As the source gave it: bmo, amc, dmh or nothing.
    report_at: datetime  # The earliest moment that fits.


def newest_line() -> LateralFromClause:
    """To be joined to events, one row for each at most."""
    s = EstimateSnapshot
    return (
        select(s.source, s.report_date, s.hour, s.eps_actual, s.taken_at)
        .where(s.company_id == EarningsEvent.company_id, s.period == EarningsEvent.period)
        .order_by(s.id.desc())
        .limit(1)
        .lateral("newest_line")
    )


async def find_earlier_report(session: AsyncSession, event: EarningsEvent) -> EarlierReport | None:
    """Needs the company of the event."""
    newest = newest_line()
    query = select(newest).select_from(EarningsEvent).join(newest, true())
    row = (await session.execute(query.where(EarningsEvent.id == event.id))).one_or_none()
    if row is None:
        return None
    country = Country(event.company.country)
    return earlier_report(Line(*row), country, event.report_at, event.refused_source_time)


def earlier_report(
    line: Line, country: Country, report_at: datetime, refused: datetime | None
) -> EarlierReport | None:
    """Only if all the time that the source means lies before `report_at`. A bare day does not
    contradict a time on that day."""
    day = line.report_date
    begins = report_time(country, day, None)
    starts, ends = report_time(country, day, line.hour), _end(country, day, line.hour)
    if line.eps_actual is not None:
        if begins > line.taken_at:
            return None  # A result before its date makes no sense.
        if starts > line.taken_at:
            starts = begins  # It came before the hour that was announced.
        ends = min(ends, line.taken_at)
    if ends > report_at or not same_report(starts, report_at) or starts == refused:
        return None
    return EarlierReport(line.source, day, line.hour, starts)


def _end(country: Country, day: date, hour: str | None) -> datetime:
    """The first moment that no longer fits."""
    if country is Country.US and hour == "bmo":
        return report_time(country, day, "dmh")
    if country is Country.US and hour == "dmh":
        return report_time(country, day, "amc")
    return report_time(country, day + timedelta(days=1), None)
