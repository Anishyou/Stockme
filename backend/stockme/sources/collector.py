import asyncio
import logging
import traceback
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import ColumnElement, Date, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import InstrumentedAttribute

from stockme.db import SessionFactory
from stockme.models import Company, EarningsEvent, Forecast, PriceQuestion
from stockme.sources.base import Allowance, RoundOverError, Source
from stockme.sources.client import SourceError
from stockme.sources.models import CollectedDay

log = logging.getLogger(__name__)

TIME_LIMIT = 600.0  # For one source and one company.
CHECK_EVERY = 3600.0
# For whoever looks back on a forecast: its news go on until the end of the day after the result,
# which can be a session later than the report, with a weekend in between.
AFTER_THE_RESULT = timedelta(days=6)
TIME_TO_CLOSE = 2.0  # The runs in flight need the rest of the time that Docker gives.

# By the database's clock, like everything that depends on time.
TODAY = cast(func.timezone("UTC", func.clock_timestamp()), Date)


@dataclass(frozen=True)
class Outcome:
    """Either what is new or what went wrong."""

    source: str
    new: int | None = None
    error: str | None = None
    round_over: bool = False  # The others need not be tried now.


class Collector:
    """Collects from all usable sources, on request and once a day.

    One process is assumed, as with runs. A second one would only do the work twice.
    """

    def __init__(self, sources: Sequence[Source], sessions: SessionFactory) -> None:
        self.sources = sources
        self.time_limit = TIME_LIMIT
        self.check_every = CHECK_EVERY
        self._sessions = sessions
        self._daily: list[asyncio.Task[None]] = []
        self._locks: defaultdict[tuple[str, int], asyncio.Lock] = defaultdict(asyncio.Lock)

    def start_daily(self) -> None:
        # Each on its own, so that a slow one does not hold up the others.
        self._daily = [
            asyncio.create_task(self._work_daily(source), name=f"daily {source.name}")
            for source in self.sources
            if source.daily
        ]

    async def close(self) -> None:
        """A day that was not finished is not marked, so the next start collects it again."""
        if self._daily:
            for task in self._daily:
                task.cancel()
            await asyncio.wait(self._daily, timeout=TIME_TO_CLOSE)

    async def collect(self, company: Company) -> list[Outcome]:
        """All sources for this company at the same time. An empty list if none covers it."""
        covering = [s for s in self.sources if company.country in s.countries]
        return await asyncio.gather(*(self._collect(source, company) for source in covering))

    async def allowances(self) -> dict[str, Allowance | None]:
        return {
            source.name: await source.allowance(await self._missing_today(source), self._sessions)
            for source in self.sources
        }

    async def _collect(self, source: Source, company: Company) -> Outcome:
        """Never fails, whatever the source does, so that others are not affected."""
        round_over = False
        try:
            # One at a time for each source and company. Otherwise the slower of two
            # collections could store its older text on top of the newer one.
            async with (
                asyncio.timeout(self.time_limit),
                self._locks[source.name, company.id],
            ):
                # Read first, so that work past midnight does not count for the new day.
                async with self._sessions() as session:
                    today = (await session.scalars(select(TODAY))).one()
                new = await source.collect(company, self._sessions)
                await self._remember(source, company, today)
            return Outcome(source.name, new=new)
        except SourceError as problem:
            error = str(problem)
            round_over = isinstance(problem, RoundOverError)
        except TimeoutError:
            error = f"Not finished within {self.time_limit:.0f} seconds. What was stored stays"
        except Exception as fault:
            _log_without_message(f"Collecting {source.name} for company {company.id}", fault)
            error = "Something went wrong inside the service. Its log says more"
        log.warning("%s, company %s: %s", source.name, company.id, error)
        return Outcome(source.name, error=error, round_over=round_over)

    async def _remember(self, source: Source, company: Company, day: date) -> None:
        done = insert(CollectedDay).values(source=source.name, company_id=company.id, day=day)
        async with self._sessions.begin() as session:
            await session.execute(done.on_conflict_do_nothing())

    async def _work_daily(self, source: Source) -> None:
        """Looks every hour for what is still missing today, so failures are tried again."""
        while True:
            await self._catch_up(source)
            await asyncio.sleep(self.check_every)

    async def _catch_up(self, source: Source) -> None:
        try:
            missing = await self._missing_today(source)
            await source.start_round(missing, self._sessions)
            for company in await source.next_up(missing, self._sessions):
                if (await self._collect(source, company)).round_over:
                    break
        except RoundOverError as problem:
            log.warning("%s: %s", source.name, problem)
        except Exception as fault:  # Such as a database that is away.
            _log_without_message(f"The daily collection of {source.name}", fault)

    async def _missing_today(self, source: Source) -> Sequence[Company]:
        collected = (
            select(CollectedDay)
            .where(
                CollectedDay.source == source.name,
                CollectedDay.company_id == Company.id,
                CollectedDay.day == TODAY,
            )
            .exists()
        )
        missing = (
            select(Company)
            .where(Company.country.in_(source.countries), ~collected)
            .order_by(Company.id)
        )
        if not source.without_event:
            now = func.clock_timestamp()
            asked = select(PriceQuestion.id).where(
                PriceQuestion.company_id == Company.id,
                (PriceQuestion.lock_before > now)
                | (
                    (PriceQuestion.closes_at > now - AFTER_THE_RESULT)
                    & _was_forecast(PriceQuestion.id)
                ),
            )
            reports = (EarningsEvent.report_at > now) | (
                (EarningsEvent.report_at > now - AFTER_THE_RESULT) & _was_forecast(EarningsEvent.id)
            )
            missing = missing.where(Company.events.any(reports) | asked.exists())
        async with self._sessions() as session:
            return (await session.scalars(missing)).all()


def _was_forecast(subject: InstrumentedAttribute[int]) -> ColumnElement[bool]:
    return select(Forecast.id).where(Forecast.event_id == subject).exists()


def _log_without_message(what: str, fault: Exception) -> None:
    """Where it happened, but not the message: that can hold what a source wrote."""
    where = "".join(traceback.format_tb(fault.__traceback__))
    log.error("%s failed with %s\n%s", what, type(fault).__name__, where)
