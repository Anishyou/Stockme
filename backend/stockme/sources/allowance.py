"""A daily number of calls, for a source that does not answer more often than that."""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.db import SessionFactory
from stockme.models import Company, EarningsEvent
from stockme.sources.client import SourceError
from stockme.sources.collector import TODAY
from stockme.sources.models import CountedRequest, RequestState

# Any number will do, as long as nothing else locks the same one.
TAKING_CALLS = 10_020

# After these, the same request is not sent again on the same day.
SETTLED = (RequestState.ANSWERED, RequestState.REFUSED)


def something_ahead() -> ColumnElement[bool]:
    """Whether a forecast about the company can be needed soon. Those companies go first.

    More reasons than a report belong here, such as an open question about its price.
    """
    return Company.events.any(EarningsEvent.report_at > func.clock_timestamp())


class Share:
    """The part of a provider's daily calls (UTC) that is for one purpose, such as news."""

    def __init__(self, provider: str, purpose: str, calls_per_day: int) -> None:
        self.provider = provider
        self.purpose = purpose
        self.calls_per_day = calls_per_day

    async def spent(self, session: AsyncSession) -> int:
        """All of it, if the provider said today that no calls are left."""
        r = CountedRequest
        spent, used_up = (
            await session.execute(
                select(
                    func.coalesce(func.sum(r.calls).filter(r.purpose == self.purpose), 0),
                    func.count().filter(r.state == RequestState.USED_UP),
                ).where(r.provider == self.provider, r.day == TODAY)
            )
        ).one()
        return self.calls_per_day if used_up else int(spent)

    @asynccontextmanager
    async def request(
        self, sessions: SessionFactory, symbol: str, company: Company | None, calls: int
    ) -> AsyncIterator[None]:
        """Put around exactly one request. Raises SourceError if it does not fit any more.

        It counts from before it is sent. What came of it is read from the SourceError that
        leaves the block. If the service stops in between, it stays counted.
        """
        async with sessions.begin() as session:
            # Two at once would both see the same calls as free.
            await session.execute(select(func.pg_advisory_xact_lock(TAKING_CALLS)))
            if await self.spent(session) + calls > self.calls_per_day:
                raise SourceError(self._refusal(calls))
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
        except SourceError as problem:
            await self._settle(sessions, row.id, *_outcome(problem.status, calls))
            raise
        await self._settle(sessions, row.id, RequestState.ANSWERED, calls)

    async def settled(self, session: AsyncSession, symbol: str) -> bool:
        """Whether this was asked today already, so that asking again brings nothing new."""
        return bool(
            await session.scalar(
                select(
                    select(CountedRequest)
                    .where(self._settled_today(), CountedRequest.symbol == symbol)
                    .exists()
                )
            )
        )

    async def line(self, session: AsyncSession, companies: Sequence[Company]) -> Sequence[Company]:
        """Who of these is still to be asked about today, in this order.

        First those with something ahead, then the others, and in both groups the one whose
        last request is the longest ago. A failed request counts as well, or else a company
        that always fails would hold up everybody. Only the one that found nothing left keeps
        its place.
        """
        r = CountedRequest
        about = (r.provider == self.provider, r.purpose == self.purpose, r.company_id == Company.id)
        had_a_turn = r.state != RequestState.USED_UP
        last = select(func.max(r.asked_at)).where(*about, had_a_turn).scalar_subquery()
        done = select(r).where(self._settled_today(), r.company_id == Company.id).exists()
        return (
            await session.scalars(
                select(Company)
                .where(Company.id.in_([company.id for company in companies]), ~done)
                .order_by(something_ahead().desc(), last.asc().nulls_first(), Company.id)
            )
        ).all()

    def _settled_today(self) -> ColumnElement[bool]:
        r = CountedRequest
        return (
            (r.provider == self.provider)
            & (r.purpose == self.purpose)
            & (r.day == TODAY)
            & r.state.in_(SETTLED)
        )

    def _refusal(self, calls: int) -> str:
        if calls > self.calls_per_day:
            return (
                f"The daily allowance is too small for {self.purpose}: one request takes {calls} "
                f"calls, and {self.calls_per_day} a day are set aside"
            )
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
        case None:  # No answer in time, but it may have arrived there.
            return RequestState.FAILED, calls
        case 200:  # The answer was of no use. The next one today would not be either.
            return RequestState.ANSWERED, calls
        case 402:
            return RequestState.USED_UP, 0
        case 404:
            return RequestState.REFUSED, calls
        case 400 | 403:
            return RequestState.REFUSED, 0
        case _:
            return RequestState.FAILED, 0
