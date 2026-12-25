"""Looks back on new results by itself, if the owner has switched that on."""

import asyncio
import logging
import traceback
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.db import SessionFactory, one_moment
from stockme.lab.counting import Scored
from stockme.lab.who import choose
from stockme.looking_back import switch
from stockme.looking_back.candidates import Candidate, find_candidates, news_time
from stockme.looking_back.desk import CannotLookBack, LookBackDesk, Prepared, in_cents, tried
from stockme.models import Forecast, LookBack, PriceResult, Question, Result
from stockme.providers import is_fake
from stockme.sources.base import Source
from stockme.sources.models import CollectedDay

log = logging.getLogger(__name__)

CHECK_EVERY = 300.0
TIME_TO_CLOSE = 2.0
# There is one try only, so it does not begin right after the day after the result. Where news are
# collected, it waits for them as well.
SETTLED_AFTER = timedelta(hours=3)


class ByItself:
    def __init__(
        self, sessions: SessionFactory, desk: LookBackDesk, news: Sequence[Source] = ()
    ) -> None:
        """With the sources that bring news every day. Nobody waits for any other."""
        self.check_every = CHECK_EVERY
        self.settled_after = SETTLED_AFTER
        # Why the last look around could not start one, such as a used up budget.
        self.problem: CannotLookBack | None = None
        self._sessions = sessions
        self._desk = desk
        self._news = news
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._work(), name="look back by itself")

    async def close(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.wait([self._task], timeout=TIME_TO_CLOSE)

    async def _work(self) -> None:
        while True:
            try:
                await self.look_around()
            except Exception as fault:  # Such as a database that is away.
                _log_without_message("Looking for new results", fault)
            await asyncio.sleep(self.check_every)

    async def look_around(self) -> list[int]:
        """Starts one for each new result that is due, and returns their numbers."""
        async with self._sessions() as session:
            await one_moment(session)
            state = await switch.read(session)
            due = [
                candidate
                for candidate in await _untried(session, state)
                if await self._is_settled(session, candidate)
            ]
        self.problem = None
        started = []
        for candidate in due:
            forecast_id = candidate.forecast.id
            try:
                prepared = await self._desk.prepare(forecast_id, state.model or "")
                await self._ask_again(prepared, state)
                started.append(await self._desk.start(prepared, by_itself=True))
            except CannotLookBack as refusal:
                self.problem = refusal  # It stays due, and nothing was spent.
            except Exception as fault:  # One odd forecast must not hold up the others.
                _log_without_message(f"Looking back on forecast {forecast_id}", fault)
        return started

    async def awaited_news(self) -> Mapping[int, date]:
        """The companies that it cannot look back on before their news are collected once more,
        with the first day (UTC) on which that brings all of them."""
        async with self._sessions() as session:
            await one_moment(session)
            now = await _now(session)
            awaited: dict[int, date] = {}
            for candidate in await _untried(session, await switch.read(session)):
                news = await news_time(session, candidate.forecast.event_id, candidate.question)
                if news.first_day <= now.astimezone(UTC).date() and now < news.last_call:
                    known = awaited.get(news.company_id, news.first_day)
                    awaited[news.company_id] = max(known, news.first_day)
        return awaited

    async def _ask_again(self, prepared: Prepared, state: switch.Switch) -> None:
        """The owner agreed to an amount. A dearer one has to wait for a new yes."""
        most, agreed = prepared.cost.at_most_usd, state.at_most_usd or Decimal(0)
        if most <= agreed:
            return
        usually = (await self._desk.foresee(prepared.model)).at_most_usd
        needed = in_cents(max(most, usually))  # So that the next one does not ask again.
        raise CannotLookBack(
            f"One can now cost up to ${needed:,}, more than the ${agreed:,} that you agreed to",
            agree_usd=needed,
        )

    async def _is_settled(self, session: AsyncSession, candidate: Candidate) -> bool:
        now = await _now(session)
        news = await news_time(session, candidate.forecast.event_id, candidate.question)
        if news.end + self.settled_after > now:
            return False
        sources = {source.name for source in self._news if news.country in source.countries}
        if not sources or news.last_call <= now:
            return True
        brought = await session.scalars(
            select(CollectedDay.source).where(
                CollectedDay.company_id == news.company_id,
                CollectedDay.source.in_(sources),
                CollectedDay.day >= news.first_day,
            )
        )
        return sources <= set(brought)


async def _untried(session: AsyncSession, state: switch.Switch) -> Sequence[Candidate]:
    """The forecasts with a new result that this switch covers and nobody has looked back on. The
    session has to look at one moment."""
    if state.since is None or state.model is None:
        return []
    found = await find_candidates(session, await _with_new_results(session, state.since))
    made_up = is_fake(state.model)
    untried = []
    for candidate in (one for own in found.values() for one in _ours(own)):
        result = candidate.result
        if (
            isinstance(candidate.judged, Scored)
            and result is not None
            and result.recorded_at > state.since
            # Real money is not for made-up forecasts, and no made-up reason for real ones.
            and candidate.forecast.made_up == made_up
            and not await tried(session, candidate.forecast.id, result, state.model)
        ):
            untried.append(candidate)
    return untried


async def _now(session: AsyncSession) -> datetime:
    now: datetime = (await session.scalars(select(func.clock_timestamp()))).one()
    return now


async def _with_new_results(session: AsyncSession, since: datetime) -> set[int]:
    """The reports and price questions with a forecast and a new result without a try."""
    results = select(Result.event_id).where(
        Result.recorded_at > since,
        exists().where(Forecast.event_id == Result.event_id, Forecast.question == Result.question),
        ~exists().where(LookBack.result_id == Result.id, LookBack.by_itself),
    )
    closes = select(PriceResult.question_id).where(
        PriceResult.recorded_at > since,
        exists().where(Forecast.event_id == PriceResult.question_id),
        ~exists().where(LookBack.price_result_id == PriceResult.id, LookBack.by_itself),
    )
    return {*await session.scalars(results), *await session.scalars(closes)}


def _ours(candidates: Sequence[Candidate]) -> list[Candidate]:
    """For each question the one forecast that stands for our agents, as chosen in
    docs/specs/034-comparison.md. Ten teams must not cost ten look backs."""
    ours = []
    for question in Question:
        own = [candidate for candidate in candidates if candidate.question is question]
        agents = choose([candidate.forecast for candidate in own]).agents
        ours += [candidate for candidate in own if agents and candidate.forecast.id == agents.id]
    return ours


def _log_without_message(what: str, fault: Exception) -> None:
    """Where it happened, but not the message: that can hold what a model wrote."""
    where = "".join(traceback.format_tb(fault.__traceback__))
    log.error("%s failed with %s\n%s", what, type(fault).__name__, where)
