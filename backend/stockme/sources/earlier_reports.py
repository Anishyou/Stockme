"""When the calendar source says that a report came earlier than its event says.

Then a forecast may have locked when the numbers were out already. Nothing is moved here: the
owner decides, see docs/specs/032-paid-runs.md.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import TIMESTAMP, case, cast, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.selectable import LateralFromClause

from stockme.models import Company, Country, EarningsEvent
from stockme.sources.finnhub_earnings import SAME_REPORT, ZONE, report_time, same_report
from stockme.sources.models import EstimateSnapshot


@dataclass(frozen=True, slots=True)
class Line:
    """One about the period of an event."""

    source: str
    report_date: date
    hour: str | None
    eps_actual: Decimal | None
    taken_at: datetime


@dataclass(frozen=True, slots=True)
class Refusal:
    """The owner keeps our time."""

    source_time: datetime
    decided_at: datetime


@dataclass(frozen=True, slots=True)
class EarlierReport:
    source: str
    report_date: date
    # As the source gave it: bmo, amc, dmh or nothing. Nothing as well for a German company, and if
    # the numbers were there before that hour.
    hour: str | None
    report_at: datetime  # The earliest moment that fits.
    seen_at: datetime | None  # The source had the reported EPS by then, which is before our time.


def newest_line() -> LateralFromClause:
    """What the source says now. To be joined to events, one row for each at most."""
    s = EstimateSnapshot
    return (
        select(s.source, s.report_date, s.hour, s.eps_actual, s.taken_at)
        .where(s.company_id == EarningsEvent.company_id, s.period == EarningsEvent.period)
        .order_by(s.id.desc())
        .limit(1)
        .lateral("newest_line")
    )


def first_sighting() -> LateralFromClause:
    """The first line that had the reported EPS, if that was before our time. Whatever the source
    stores later, the numbers were out by then. To be joined to events with their companies."""
    s = EstimateSnapshot
    zone = case({str(c): str(z) for c, z in ZONE.items()}, value=Company.country)
    day_begins = func.timezone(zone, cast(s.report_date, TIMESTAMP))
    return (
        select(s.source, s.report_date, s.hour, s.eps_actual, s.taken_at)
        .where(
            s.company_id == EarningsEvent.company_id,
            s.period == EarningsEvent.period,
            s.eps_actual.is_not(None),
            s.taken_at <= EarningsEvent.report_at,
            # A result before its date makes no sense, and further away it is another report.
            day_begins <= s.taken_at,
            day_begins >= EarningsEvent.report_at - SAME_REPORT,
        )
        .order_by(s.id)
        .limit(1)
        .lateral("first_sighting")
    )


async def find_earlier_report(
    session: AsyncSession, event: EarningsEvent, *, refused_too: bool = False
) -> EarlierReport | None:
    """Needs the company of the event."""
    newest, seen = newest_line(), first_sighting()
    query = (
        select(newest, seen)
        .select_from(EarningsEvent)
        .join(Company, Company.id == EarningsEvent.company_id)
        .join(newest, true())
        .outerjoin(seen, true())
    )
    row = (await session.execute(query.where(EarningsEvent.id == event.id))).one_or_none()
    if row is None:
        return None
    return earlier_report(
        Line(*row[:5]),
        Line(*row[5:]) if row[5] is not None else None,
        Country(event.company.country),
        event.report_at,
        None if refused_too else refusal(event.refused_source_time, event.time_decided_at),
    )


def refusal(source_time: datetime | None, decided_at: datetime | None) -> Refusal | None:
    return Refusal(source_time, decided_at) if source_time and decided_at else None


def earlier_report(
    newest: Line, seen: Line | None, country: Country, report_at: datetime, refused: Refusal | None
) -> EarlierReport | None:
    """What contradicts our time and is not refused yet, the earliest if there are two."""
    found = []
    if seen and not (refused and seen.taken_at <= refused.decided_at):
        found.append(_seen(seen, country))
    # The same line says nothing new later. Another date or hour does.
    if not seen or (newest.report_date, newest.hour) != (seen.report_date, seen.hour):
        named = _named(newest, country, report_at)
        if named and not (refused and named.report_at == refused.source_time):
            found.append(named)
    near = [earlier for earlier in found if same_report(earlier.report_at, report_at)]
    return min(near, key=lambda earlier: earlier.report_at, default=None)


def _seen(line: Line, country: Country) -> EarlierReport:
    starts, hour = report_time(country, line.report_date, line.hour), line.hour
    if starts > line.taken_at:  # It came before the hour that was announced.
        starts, hour = report_time(country, line.report_date, None), None
    return EarlierReport(line.source, line.report_date, _told(hour, country), starts, line.taken_at)


def _named(line: Line, country: Country, report_at: datetime) -> EarlierReport | None:
    """Only if all the time that the source means lies before ours. A bare day does not contradict
    a time on that day."""
    day = line.report_date
    if line.eps_actual is not None and report_time(country, day, None) > line.taken_at:
        return None  # A result before its date makes no sense.
    if _end(country, day, line.hour) > report_at:
        return None
    starts = report_time(country, day, line.hour)
    return EarlierReport(line.source, day, _told(line.hour, country), starts, None)


def _told(hour: str | None, country: Country) -> str | None:
    """Nobody knows yet which market the hour of a German company refers to, see spec 012."""
    return hour if country is Country.US else None


def _end(country: Country, day: date, hour: str | None) -> datetime:
    """The first moment that no longer fits."""
    if country is Country.US and hour == "bmo":
        return report_time(country, day, "dmh")
    if country is Country.US and hour == "dmh":
        return report_time(country, day, "amc")
    return report_time(country, day + timedelta(days=1), None)
