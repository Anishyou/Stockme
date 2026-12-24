"""Earnings dates and estimates from the calendar of Finnhub.

Written from Finnhub's public description of its API, before there was a key. No real
answer has been seen yet, so everything in one is checked before it is used. See
docs/specs/012-earnings-dates.md.
"""

import logging
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Self
from zoneinfo import ZoneInfo

from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.config import Settings
from stockme.db import SessionFactory
from stockme.models import Company, Country, EarningsEvent, EpsBasis, Result, Run
from stockme.sources.base import Source, filled
from stockme.sources.client import Http, Site, SourceError
from stockme.sources.collector import TODAY
from stockme.sources.finnhub_news import HOST, PAUSE
from stockme.sources.models import EstimateSnapshot

log = logging.getLogger(__name__)

# One quarter and a few days, so that the next report is always in sight. The free
# plan goes back one month.
AHEAD = timedelta(days=100)
BACK = timedelta(days=28)

# Two reports of one company are never this close together, so within it another
# period can only be another name for the same report.
SAME_REPORT = timedelta(days=21)

# Finnhub: "EPS and Revenue in this endpoint are non-GAAP". It makes no exception for
# other countries and names no currency, so the home currency is our assumption.
BASIS = EpsBasis.ADJUSTED
CURRENCY = {Country.US: "USD", Country.DE: "EUR"}

ZONE = {Country.US: ZoneInfo("America/New_York"), Country.DE: ZoneInfo("Europe/Berlin")}

HOURS = ("bmo", "amc", "dmh")  # Before the market opens, after it closes, in between.
MOST_EPS = 10**9
MOST_REVENUE = 10**18


@dataclass(frozen=True)
class Entry:
    """One report as the calendar has it now."""

    period: str
    report_date: date
    hour: str | None
    eps_estimate: Decimal | None
    eps_actual: Decimal | None
    revenue_estimate: Decimal | None
    revenue_actual: Decimal | None


class FinnhubEarnings(Source):
    name = "finnhub-earnings"
    needs = "FINNHUB_API_KEY"
    countries = frozenset(CURRENCY)
    daily = True
    without_event = True

    def __init__(self, site: Site) -> None:
        self._site = site

    @classmethod
    def from_settings(cls, settings: Settings, http: Http) -> Self | None:
        key = filled(settings.finnhub_api_key)
        return cls(http.only({HOST: PAUSE}, {"X-Finnhub-Token": key})) if key else None

    async def collect(self, company: Company, sessions: SessionFactory) -> int:
        """Returns the number of new snapshots."""
        async with sessions() as session:
            now = await _clock(session)
        first, last = now.astimezone(UTC).date() - BACK, now.astimezone(UTC).date() + AHEAD
        country = Country(company.country)
        symbol = symbol_for(country, company.ticker)
        asked = {"from": first.isoformat(), "to": last.isoformat(), "symbol": symbol}
        if country is not Country.US:
            asked["international"] = "true"
        answer = await self._site.json(f"https://{HOST}/api/v1/calendar/earnings", asked)

        by_period: defaultdict[str, set[Entry]] = defaultdict(set)
        for entry in read_answer(answer, symbol):
            if first <= entry.report_date <= last:
                by_period[entry.period].add(entry)
        chosen = [choose(entries, country, now) for entries in by_period.values()]
        chosen.sort(key=lambda entry: (entry.report_date, entry.period))
        async with sessions.begin() as session:
            new = [await _keep(session, company.id, self.name, entry) for entry in chosen]
        async with sessions.begin() as session:
            await _follow(session, company.id, country, chosen)
        return sum(new)


def symbol_for(country: Country, ticker: str) -> str:
    """Finnhub adds the code of the exchange to all symbols from outside the US."""
    return ticker if country is Country.US else f"{ticker.removesuffix('.DE')}.DE"


def read_answer(answer: Any, symbol: str) -> list[Entry]:
    """The entries about this symbol. Raises SourceError if none of them can be read."""
    items = answer.get("earningsCalendar") if isinstance(answer, dict) else None
    if not isinstance(items, list):
        raise SourceError(f"{HOST} sent an answer without an earnings calendar")
    entries: list[Entry] = []
    foreign = unreadable = 0
    for item in items:
        named = item.get("symbol") if isinstance(item, dict) else None
        if isinstance(named, str) and named != symbol:
            foreign += 1  # The same ticker can be another company at another exchange.
            continue
        try:
            if not isinstance(named, str):
                raise ValueError("symbol")
            entries.append(_read(item))
        except ValueError:
            unreadable += 1
    if unreadable and not entries:
        raise SourceError(f"{HOST} sent an earnings calendar that cannot be understood")
    if foreign or unreadable:
        log.warning(
            "%s: left out %s entries for other symbols and %s that cannot be understood",
            FinnhubEarnings.name,
            foreign,
            unreadable,
        )
    return entries


def _read(item: dict[str, Any]) -> Entry:
    """Raises ValueError. A value that is missing or null is fine, one of a wrong type is
    not: nobody knows what else is wrong with such an entry."""
    written, year, quarter = item.get("date"), item.get("year"), item.get("quarter")
    if not isinstance(written, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", written):
        raise ValueError("date")
    day = date.fromisoformat(written)
    # type() because True is an int as well.
    if type(year) is not int or type(quarter) is not int or quarter not in range(1, 5):
        raise ValueError("period")
    # A fiscal year begins up to a year before the calendar year of the same number, or
    # after it. Anything further off is not the year of this report.
    if abs(year - day.year) > 1 or not 2000 <= year <= 2099:
        raise ValueError("year")
    hour = item.get("hour")
    if hour is not None and not isinstance(hour, str):
        raise ValueError("hour")
    return Entry(
        period=f"{year}-Q{quarter}",
        report_date=day,
        hour=hour if hour in HOURS else None,
        eps_estimate=_number(item.get("epsEstimate"), MOST_EPS),
        eps_actual=_number(item.get("epsActual"), MOST_EPS),
        revenue_estimate=_number(item.get("revenueEstimate"), MOST_REVENUE),
        revenue_actual=_number(item.get("revenueActual"), MOST_REVENUE),
    )


def _number(value: object, most: int) -> Decimal | None:
    if value is None:
        return None
    # Written this way round, the check also refuses NaN, which Python reads from JSON.
    if isinstance(value, bool) or not isinstance(value, int | float) or not abs(value) < most:
        raise ValueError("number")
    return Decimal(str(value))  # The digits as they were written, not the nearest float.


def report_time(country: Country, day: date, hour: str | None) -> datetime:
    """The earliest moment that fits, because a forecast has to lock before the report."""
    at = time()  # Before the market opens, or not known.
    # Nobody knows yet which market the hour of a German company refers to.
    if country is Country.US and hour == "dmh":
        at = time(9, 30)
    elif country is Country.US and hour == "amc":
        at = _new_york_closes(day)
    return datetime.combine(day, at, ZONE[country]).astimezone(UTC)


def _new_york_closes(day: date) -> time:
    after_thanksgiving = day.month == 11 and day.weekday() == 4 and 23 <= day.day <= 29
    if after_thanksgiving or (day.month, day.day) in ((7, 3), (12, 24)):
        return time(13)
    return time(16)


def _due(entry: Entry, country: Country, now: datetime) -> datetime:
    at = report_time(country, entry.report_date, entry.hour)
    if entry.eps_actual is not None and at > now:
        # The report is out before the hour that was announced, so only the day is left.
        return report_time(country, entry.report_date, None)
    return at


def choose(entries: Iterable[Entry], country: Country, now: datetime) -> Entry:
    """One of several entries for a period, the same one whatever their order.

    One with a reported EPS comes first, then the earliest that is still ahead. Too
    early costs a little time, too late would let a forecast lock after the report.
    """

    def rank(entry: Entry) -> tuple[bool, bool, datetime, bool, str]:
        due = _due(entry, country, now)
        return entry.eps_actual is None, due <= now, due, entry.eps_estimate is None, str(entry)

    first, *others = sorted(entries, key=rank)
    if others:
        log.warning("%s: %s entries for %s", FinnhubEarnings.name, len(others) + 1, first.period)
    return first


async def _clock(session: AsyncSession) -> datetime:
    now: datetime = (await session.scalars(select(func.clock_timestamp()))).one()
    return now


async def _keep(session: AsyncSession, company_id: int, source: str, entry: Entry) -> bool:
    """Stores the entry unless it is what was stored last on this day."""
    s = EstimateSnapshot
    last = await session.scalar(
        select(s)
        .where(
            s.company_id == company_id,
            s.source == source,
            s.period == entry.period,
            s.day == TODAY,
        )
        .order_by(s.number.desc())
        .limit(1)
    )
    values = asdict(entry)
    if last is not None and all(getattr(last, name) == value for name, value in values.items()):
        return False
    session.add(s(company_id=company_id, source=source, **values))
    return True


def same_report(one: datetime, other: datetime) -> bool:
    return abs(one - other) <= SAME_REPORT


async def in_use(session: AsyncSession, event: EarningsEvent) -> bool:
    """Whether the event has runs or results, which are about one report and one basis."""
    used = exists().where(Run.event_id == event.id) | exists().where(Result.event_id == event.id)
    return (await session.scalars(select(used))).one()


async def _follow(
    session: AsyncSession, company_id: int, country: Country, answer: list[Entry]
) -> None:
    """Brings the events of a company in line with the calendar, then adds what is new.

    An event belongs to the report near its time. Its period only decides if that leaves a
    choice, because Finnhub may rename quarters. The rules are in a table in the spec.
    """
    events = await session.scalars(
        select(EarningsEvent)
        .where(EarningsEvent.company_id == company_id)
        .order_by(EarningsEvent.id)
        # A change by the owner or a lock at this moment comes before this or after it.
        .with_for_update()
    )
    known = list(events)
    now = await _clock(session)  # Read after the wait.
    dues: dict[Entry, datetime] = {}
    for entry in answer:
        due = _due(entry, country, now)
        if entry.eps_actual is not None and due > now:
            log.warning("%s: a result for %s before its date", FinnhubEarnings.name, entry.period)
        else:
            dues[entry] = due

    for event in known:
        own = next((entry for entry in dues if entry.period == event.period), None)
        if event.report_at <= now:
            if own and (dues[own] > now or dues[own] < event.report_at):
                log.warning("Event %s: passed, but the source now says %s", event.id, dues[own])
            continue
        near = [entry for entry in dues if same_report(dues[entry], event.report_at)]
        if own and (own in near or not near):
            due = dues[own]
            if own not in near and (
                any(e is not event and same_report(e.report_at, due) for e in known)
                or (due > event.report_at and await in_use(session, event))
            ):
                due = event.report_at  # That is another report, not a new date for this one.
        else:
            due = min([event.report_at, *(dues[entry] for entry in near)])
        if event.report_at_follows_source:
            event.report_at = due
        elif due < event.report_at:
            log.warning("Event %s: the source has an earlier report time, %s", event.id, due)
        # Nobody expects an answer yet about a report beyond the days that were asked for.
        if near != [own] and (near or own or event.report_at <= now + AHEAD):
            names = ", ".join(entry.period for entry in near) or "nothing"
            text = "Event %s: the source has %s near its time, which is now %s"
            log.warning(text, event.id, names, event.report_at)
        if own and dues[own] > now and same_report(dues[own], event.report_at):
            _fill_in(event, own, country)

    times = [event.report_at for event in known]
    for entry, due in dues.items():
        if due > now and not any(same_report(due, time) for time in times):
            await _add(session, company_id, country, entry, due)
            times.append(due)


def _fill_in(event: EarningsEvent, entry: Entry, country: Country) -> None:
    """The estimate. Without one today, the last one stays."""
    if entry.eps_estimate is None or not event.eps_estimate_follows_source:
        return
    if (event.eps_basis, event.currency) != (BASIS, CURRENCY[country]):
        log.warning("Event %s: the estimate has another basis or currency", event.id)
        return
    event.eps_estimate = _rounded(entry.eps_estimate)


async def _add(
    session: AsyncSession, company_id: int, country: Country, entry: Entry, due: datetime
) -> None:
    row = insert(EarningsEvent).values(
        company_id=company_id,
        period=entry.period,
        report_at=due,
        report_at_follows_source=True,
        eps_estimate=None if entry.eps_estimate is None else _rounded(entry.eps_estimate),
        eps_estimate_follows_source=True,
        eps_basis=BASIS,
        currency=CURRENCY[country],
    )
    # Another event can have this name, also one that the owner adds at this moment.
    row = row.on_conflict_do_nothing(constraint="uq_earnings_events_company_period")
    if await session.scalar(row.returning(EarningsEvent.id)) is None:
        log.warning("%s: %s is taken by another event", FinnhubEarnings.name, entry.period)


def _rounded(eps: Decimal) -> Decimal:
    """As the event stores it, so that the same estimate is not a change."""
    return eps.quantize(Decimal("0.0001"))


async def reported_already(
    session: AsyncSession, event: EarningsEvent, now: datetime
) -> str | None:
    """Why no run can start, if the source said last that the report of this event is out.
    The owner's report time can be later than the real one."""
    s = EstimateSnapshot
    last = await session.scalar(
        select(s)
        .where(s.company_id == event.company_id, s.period == event.period)
        .order_by(s.id.desc())
        .limit(1)
    )
    country = Country(event.company.country)
    if last is None or last.eps_actual is None:
        return None
    day = report_time(country, last.report_date, None)
    # Further away it is another report, such as one that the owner calls by another name.
    if day > now or not same_report(day, event.report_at):
        return None
    return (
        f"{last.source} says that {last.period} was reported on {last.report_date}, with an EPS "
        f"of {last.eps_actual:f}, so this can no longer be forecast. If that was another "
        f"report, correct the report time of the event with PATCH /api/events/{event.id}"
    )
