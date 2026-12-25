"""A daily number of calls, for a source that does not answer more often than that."""

from collections.abc import AsyncIterator, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import ColumnElement, case, delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.db import SessionFactory
from stockme.models import Company, EarningsEvent, PriceQuestion
from stockme.sources.base import RoundOverError
from stockme.sources.client import NotSentError, SourceError
from stockme.sources.collector import TODAY
from stockme.sources.models import CountedRequest, RequestState

# Any number will do, as long as nothing else locks the same one.
TAKING_CALLS = 10_020

# After these, the same request is not sent again on the same day.
SETTLED = (RequestState.ANSWERED, RequestState.REFUSED)

NOTHING_TODAY = (
    "The source refused this today, or sent nothing usable. It is asked again from 00:00 UTC"
)

# How long the provider is left alone after it said that no calls are left. Not the whole
# day, because it may count its days in another way, or the plan may have been changed.
CLOSED_FOR = timedelta(hours=6)

# Whoever is asked about: the id of a company, or the symbol of an index.
Subject = int | str


def something_ahead() -> ColumnElement[bool]:
    """Whether a forecast about the company can still be made. Its news come first."""
    open_question = exists().where(
        PriceQuestion.company_id == Company.id,
        PriceQuestion.lock_before > func.clock_timestamp(),
    )
    return Company.events.any(EarningsEvent.report_at > func.clock_timestamp()) | open_question


@dataclass(frozen=True)
class Past:
    """The requests of one share so far."""

    today: date
    turns: dict[Subject, datetime]  # The last one of each. Who is missing never had one.
    settled: frozenset[Subject]  # Asking again today would bring nothing new.
    refused: frozenset[Subject]  # Those of them that got no answer they can use.

    def line(self, subjects: Iterable[Subject]) -> list[Subject]:
        """Who is still to be asked about today, the longest wait first.

        Between those that never had a turn, the order in which they were given stays.
        """
        waiting = [subject for subject in subjects if subject not in self.settled]
        never = datetime.min.replace(tzinfo=UTC)
        return sorted(waiting, key=lambda subject: self.turns.get(subject, never))

    def days_without(self, subject: Subject) -> int | None:
        """None if it never had a turn."""
        last = self.turns.get(subject)
        return (self.today - last.astimezone(UTC).date()).days if last else None

    def had_turn_since(self, subject: Subject, day: date) -> bool:
        last = self.turns.get(subject)
        return last is not None and last.astimezone(UTC).date() >= day


class Share:
    """The part of a provider's daily calls (UTC) that is for one purpose, such as news."""

    def __init__(self, provider: str, purpose: str, calls_per_day: int) -> None:
        self.provider = provider
        self.purpose = purpose
        self.calls_per_day = calls_per_day

    async def spent(self, session: AsyncSession) -> int:
        """Today. All of it for some hours after the provider said that no calls are left."""
        if await self._closed(session):
            return self.calls_per_day
        r = CountedRequest
        spent = select(func.coalesce(func.sum(r.calls), 0)).where(*self._mine(), r.day == TODAY)
        return int((await session.scalars(spent)).one())

    async def left(self, session: AsyncSession) -> int:
        """Never less than 0, also if the allowance was lowered during the day."""
        return max(self.calls_per_day - await self.spent(session), 0)

    async def past(self, session: AsyncSession) -> Past:
        """A failed request was a turn as well, or a company that always fails would hold up
        everybody. Only who was told that nothing is left keeps the place in the line."""
        r = CountedRequest
        index = case((r.company_id.is_(None), r.symbol))
        rows = await session.execute(
            select(
                r.company_id,
                index,
                func.max(r.asked_at).filter(r.state != RequestState.USED_UP),
                func.bool_or((r.day == TODAY) & r.state.in_(SETTLED)),
                func.bool_or((r.day == TODAY) & (r.state == RequestState.REFUSED)),
            )
            .where(*self._mine())
            .group_by(r.company_id, index)
        )
        turns: dict[Subject, datetime] = {}
        settled, refused = set(), set()
        for company_id, symbol, last, is_settled, is_refused in rows:
            subject: Subject = symbol if company_id is None else company_id
            if last:
                turns[subject] = last
            if is_settled:
                settled.add(subject)
            if is_refused:
                refused.add(subject)
        today = (await session.scalars(select(TODAY))).one()
        return Past(today, turns, frozenset(settled), frozenset(refused))

    @asynccontextmanager
    async def request(
        self, sessions: SessionFactory, symbol: str, company: Company | None, calls: int
    ) -> AsyncIterator[None]:
        """Put around exactly one request. Raises RoundOverError if it does not fit any more.

        It counts from before it is sent. What came of it is read from the SourceError that
        leaves the block. If the service stops in between, it stays counted.
        """
        async with sessions.begin() as session:
            # Two at once would both see the same calls as free.
            await session.execute(select(func.pg_advisory_xact_lock(TAKING_CALLS)))
            if calls > await self.left(session):
                raise RoundOverError(await self._refusal(session, calls))
            row = CountedRequest(
                provider=self.provider,
                purpose=self.purpose,
                symbol=symbol,
                company_id=company.id if company else None,
                day=await session.scalar(select(TODAY)),
                calls=calls,
                state=RequestState.OPEN,
            )
            session.add(row)
        try:
            yield
        except NotSentError as problem:
            # As if it had never been tried: no calls, and no turn.
            async with sessions.begin() as session:
                await session.execute(delete(CountedRequest).where(CountedRequest.id == row.id))
            raise RoundOverError(str(problem)) from None
        except SourceError as problem:
            await self._settle(sessions, row.id, *_outcome(problem.status, calls))
            raise
        await self._settle(sessions, row.id, RequestState.ANSWERED, calls)

    def _mine(self) -> Sequence[ColumnElement[bool]]:
        return CountedRequest.provider == self.provider, CountedRequest.purpose == self.purpose

    async def _closed(self, session: AsyncSession) -> bool:
        """The provider counts all purposes together, so this closes every share of it."""
        r = CountedRequest
        said_so = select(r).where(
            r.provider == self.provider,
            r.day == TODAY,
            r.state == RequestState.USED_UP,
            r.asked_at > func.clock_timestamp() - CLOSED_FOR,
        )
        return bool(await session.scalar(select(said_so.exists())))

    async def _refusal(self, session: AsyncSession, calls: int) -> str:
        if calls > self.calls_per_day:
            return (
                f"The daily allowance is too small for {self.purpose}: one request takes {calls} "
                f"calls, and {self.calls_per_day} a day are set aside"
            )
        if await self._closed(session):
            hours = CLOSED_FOR // timedelta(hours=1)
            return f"The source says that no calls are left. It is left alone for {hours} hours"
        return f"The calls for {self.purpose} are used up for today. New ones come at 00:00 UTC"

    async def _settle(
        self, sessions: SessionFactory, number: int, state: RequestState, calls: int
    ) -> None:
        async with sessions.begin() as session:
            await session.execute(
                update(CountedRequest)
                .where(CountedRequest.id == number)
                .values(state=state, calls=calls)
            )


def _outcome(status: int | None, calls: int) -> tuple[RequestState, int]:
    """What a request that ended like this counts. EODHD says that refusals are free, except
    for unknown symbols. When in doubt, it counts."""
    match status:
        case None:  # No answer in time, but the request may have arrived.
            return RequestState.FAILED, calls
        case 402:
            return RequestState.USED_UP, 0
        case 200 | 404:  # With 200, the answer was of no use. The next one would not be either.
            return RequestState.REFUSED, calls
        case 400 | 403:
            return RequestState.REFUSED, 0
        case _:
            return RequestState.FAILED, 0
