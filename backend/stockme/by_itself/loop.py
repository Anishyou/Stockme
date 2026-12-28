"""Starts forecasts by itself, if the owner has switched that on."""

import asyncio
from collections import Counter
from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from functools import partial

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from stockme.api.schemas import RunIn
from stockme.api.starting import NoPress, Starter, highest, start_on_price, start_on_report
from stockme.by_itself import switch
from stockme.by_itself.outlook import Outlook, Start, read
from stockme.chat.estimate import ASSUMED, Estimate, estimate
from stockme.db import (
    UNIQUE_VIOLATION,
    SessionFactory,
    database_clock,
    error_code,
    one_moment,
)
from stockme.forecasting.instructions import read_instructions
from stockme.forecasting.monthly import wait_for_turn
from stockme.forecasting.obstacles import BlockedBy, CannotStart
from stockme.forecasting.repeats import CountingWord, foresee_counting
from stockme.looking_back.by_itself import log_without_message
from stockme.models import (
    AgentCall,
    Company,
    EarningsEvent,
    Horizon,
    Lineup,
    NotStarted,
    PriceQuestion,
    Role,
    Run,
    RunStatus,
    StartNote,
    SubjectKind,
)
from stockme.questions.asking import Wish, store, work_out
from stockme.questions.closes import Closes
from stockme.questions.terms import CannotAsk, Refusal
from stockme.sources.base import Source
from stockme.sources.documents import NothingToRead
from stockme.sources.models import CollectedDay

CHECK_EVERY = 300.0
TIME_TO_CLOSE = 2.0
# A run that has called no model for so long is a leftover, and not one at work in another loop.
# Before its first call it can wait for three price lists that do not answer, about 9 minutes.
LEFT_BEHIND = timedelta(minutes=15)

REASONS: dict[StrEnum | None, NotStarted] = {
    BlockedBy.NO_KEY: NotStarted.NO_KEY,
    BlockedBy.NO_BUDGET: NotStarted.NO_BUDGET,
    BlockedBy.BUDGET_TOO_LOW: NotStarted.BUDGET_TOO_LOW,
    BlockedBy.NO_PRICE: NotStarted.NO_PRICE,
    BlockedBy.OVER_RUN_BUDGET: NotStarted.NO_PRICE,
    BlockedBy.REPORTED: NotStarted.REPORTED,
    NothingToRead.NOTHING_STORED: NotStarted.NOTHING_TO_READ,
    NothingToRead.ALL_TOO_LONG: NotStarted.NOTHING_TO_READ,
    Refusal.NO_SOURCE: NotStarted.NO_CLOSE,
    Refusal.NO_CLOSE: NotStarted.NO_CLOSE,
    Refusal.CLOSE_TOO_OLD: NotStarted.NO_CLOSE,
}


class InTheWay(Exception):
    """Why this one waits. The owner reads it."""

    def __init__(self, reason: NotStarted, text: str, agree_usd: Decimal | None = None) -> None:
        super().__init__(text)
        self.reason = reason
        self.agree_usd = agree_usd


class NotNeeded(Exception):
    """The switch has changed or somebody was faster."""


async def foresee(lineup: Lineup, starter: Starter) -> Estimate:
    """What one run costs, before there is anything to read. Needs the agents."""
    agents = Counter((Role(agent.role), agent.model) for agent in lineup.agents)
    return await estimate(
        agents,
        None,
        ASSUMED,
        starter.ask_prices,
        starter.run_budget_usd,
        instructions=read_instructions(lineup.instructions),
    )


class ForecastsByItself:
    def __init__(
        self,
        sessions: SessionFactory,
        starter: Starter,
        closes: Closes | None,
        news: Sequence[Source] = (),
    ) -> None:
        """With the sources that bring news every day. Nobody waits for any other."""
        self.check_every = CHECK_EVERY
        self._sessions = sessions
        self._starter = starter
        self._closes = closes
        self._news = news
        self._task: asyncio.Task[None] | None = None
        self._last_look: datetime | None = None
        self._too_late: frozenset[int] = frozenset()  # The reports, at that look.

    def start(self) -> None:
        self._task = asyncio.create_task(self._work(), name="forecasts by itself")

    async def close(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.wait([self._task], timeout=TIME_TO_CLOSE)

    async def _work(self) -> None:
        while True:
            # First, so that after a pause the collection of the day gets a start.
            await asyncio.sleep(self.check_every)
            try:
                while (run_id := await self.look_around()) is not None:
                    await self._starter.runner.wait(run_id)
            except Exception as fault:  # Such as a database that is away.
                log_without_message("Looking for forecasts to start", fault)

    async def look_around(self) -> int | None:
        """Starts the most urgent run that can start, and returns its number."""
        await self._end_leftovers()
        async with self._sessions() as session:
            await one_moment(session)
            outlooks = [await read(session, kind) for kind in SubjectKind]
            busy = await session.scalar(
                select(exists().where(Run.by_itself, Run.status == RunStatus.RUNNING))
            )
            due = [
                (outlook, start)
                for outlook in outlooks
                for start in outlook.coming()
                if not busy
                and start.slot.window.opens <= outlook.now
                and await self._is_ready(session, start, outlook.now)
            ]
        for outlook in outlooks:
            if outlook.kind is SubjectKind.EARNINGS:
                await self._note_moved(outlook)
        # One model alone comes right after its team, and then whoever has the least time left.
        due.sort(key=lambda one: (one[1].after is None, one[1].slot.window.ends))
        for outlook, start in due:
            try:
                return await self._start(start)
            except NotNeeded:
                continue
            except InTheWay as reason:
                met = reason
            except Exception as fault:  # One odd company must not hold up the others.
                log_without_message(f"Starting a forecast for {start.slot.key}", fault)
                text = "Something went wrong inside the service. Its log says more"
                met = InTheWay(NotStarted.OTHER, text)
            if met.agree_usd:
                met.agree_usd = await self._for_both(start, met.agree_usd)
            await self._note(outlook, start, met)
        return None

    async def _end_leftovers(self) -> None:
        """A run that says it is at work although nobody works on it would block all others until
        the next restart."""
        async with self._sessions() as session:
            since = await database_clock(session) - LEFT_BEHIND
            called = exists().where(AgentCall.run_id == Run.id, AgentCall.started_at >= since)
            open_runs = await session.scalars(
                select(Run.id).where(
                    Run.by_itself,
                    Run.status == RunStatus.RUNNING,
                    Run.started_at < since,
                    ~called,
                )
            )
        for run_id in open_runs:
            if not self._starter.runner.is_working(run_id):
                await self._starter.runner.stop(run_id)

    async def _is_ready(self, session: AsyncSession, start: Start, now: datetime) -> bool:
        try:
            return await self._has_settled(session, start, now)
        except Exception as fault:
            log_without_message(f"Checking what has come in for {start.slot.key}", fault)
            return False

    async def _has_settled(self, session: AsyncSession, start: Start, now: datetime) -> bool:
        """Whether the news of the day are in, and for a share price the close of the week."""
        slot = start.slot
        if start.after or now >= slot.window.waits_until:
            return True
        if slot.week and self._closes:
            last = await self._closes.latest_close(session, slot.company)
            if last is None or last.day < slot.week:
                return False
        sources = {one.name for one in self._news if slot.company.country in one.countries}
        brought = await session.scalars(
            select(CollectedDay.source).where(
                CollectedDay.company_id == slot.company.id,
                CollectedDay.source.in_(sources),
                CollectedDay.day >= slot.window.news_of,
            )
        )
        return sources <= set(brought)

    async def _start(self, start: Start) -> int:
        agreed, limit = start.time.at_most_usd, self._starter.run_budget_usd
        body = RunIn(
            lineup_id=start.lineup_id,
            documents_of_run=start.after.id if start.after else None,
            # So it stops before it costs more, whatever was foreseen.
            budget_usd=None if agreed is None else min(agreed, limit),
        )
        try:
            async with self._sessions() as session:
                no_press = NoPress(
                    partial(self._look_once_more, session, start),
                    # The amount is for either. One model must not hold back what a team needs.
                    own_cost_only=start.after is not None,
                )
                if event := start.slot.event:
                    return await start_on_report(session, event.id, body, self._starter, no_press)
                question = await self._ask(session, start)
                return await start_on_price(session, question, body, self._starter, no_press)
        except (CannotStart, CannotAsk) as refusal:
            word = refusal.word if isinstance(refusal, CannotStart) else refusal.refusal
            reason = REASONS.get(word, NotStarted.OTHER)
            raise InTheWay(reason, str(refusal)) from None
        except IntegrityError as error:
            if error_code(error) == UNIQUE_VIOLATION:  # Another loop was faster.
                raise NotNeeded from None
            raise

    async def _ask(self, session: AsyncSession, start: Start) -> PriceQuestion:
        """The question of this week. It is stored together with its run, or not at all."""
        if start.after:
            return await self._find(session, start.after.subject_id)
        if self._closes is None:
            raise CannotAsk(Refusal.NO_SOURCE, "No source of daily prices is set up")
        company = await session.get_one(Company, start.slot.company.id)
        last = await self._closes.latest_close(session, company)
        # Every company starts from the same day, and nobody asks about a week that is half over.
        if last is None or (start.slot.week and last.day < start.slot.week):
            raise InTheWay(
                NotStarted.NO_CLOSE, f"The close of {start.slot.week} has not come in yet"
            )
        wish = Wish(Horizon.WEEK, day=None, level=None)
        now = await database_clock(session)
        try:
            question = await work_out(session, self._closes, company, wish, now)
            await store(session, question)
        except CannotAsk as refusal:
            if refusal.question_id is None:
                raise
            return await self._find(session, refusal.question_id)
        await session.refresh(question, ["company"])
        return question

    async def _find(self, session: AsyncSession, question_id: int) -> PriceQuestion:
        company = selectinload(PriceQuestion.company)
        return await session.get_one(PriceQuestion, question_id, options=[company])

    async def _look_once_more(
        self, session: AsyncSession, start: Start, run: Run, price: Estimate | None
    ) -> None:
        """Whoever changes the switch waits for the same turn, so what is read here holds."""
        await wait_for_turn(session)
        slot = start.slot
        kind = SubjectKind.EARNINGS if slot.event else SubjectKind.PRICE
        if (await switch.read(session, kind)).now != start.time:
            raise NotNeeded
        same = exists().where(Run.event_id == run.event_id, Run.lineup_id == start.lineup_id)
        if await session.scalar(select(same)):
            if slot.event:
                raise NotNeeded
            # Asked before this week was over, so the outlook does not count it for this one.
            raise InTheWay(NotStarted.OTHER, "This team has worked on the same question before")
        if slot.event:
            company = joinedload(EarningsEvent.company)
            event = await session.get_one(  # Read again, because the start has read it before.
                EarningsEvent, slot.event.id, options=[company], populate_existing=True
            )
            read_by_run = (run.eps_estimate, run.eps_basis, run.currency)
            if event.report_at != slot.event.report_at or read_by_run != (
                event.eps_estimate,
                event.eps_basis,
                event.currency,
            ):
                raise NotNeeded  # The next look knows what is new.
            if event.eps_estimate is None:
                raise InTheWay(
                    NotStarted.NO_ESTIMATE, "Nobody knows yet what analysts expect to be earned"
                )
            counting = await foresee_counting(
                session, event, start.lineup_id, free=True, usual_usd=None
            )
            if counting and counting.word is CountingWord.TIME_DISPUTED:
                raise InTheWay(NotStarted.REPORTED, counting.text)
        if price is not None:
            self._keep_to_the_amount(start, price)

    def _keep_to_the_amount(self, start: Start, price: Estimate) -> None:
        """The owner agreed to an amount. A dearer run has to wait for a new yes."""
        most, agreed = highest(price, self._starter), start.time.at_most_usd or Decimal(0)
        if most is None:
            raise InTheWay(NotStarted.NO_PRICE, price.refused or price.warnings[0])
        if most > agreed:
            raise InTheWay(
                NotStarted.DEARER,
                f"One run can now cost more than the ${agreed:,} that you agreed to",
                agree_usd=most,
            )

    async def _for_both(self, start: Start, most: Decimal) -> Decimal:
        """An amount that is enough for the team and one model alone, so that the next of them
        does not ask again."""
        chosen = select(Lineup).where(Lineup.id.in_([start.time.team, start.time.alone]))
        try:
            async with self._sessions() as session:
                lineups = (await session.scalars(chosen.options(selectinload(Lineup.agents)))).all()
            costs = [highest(await foresee(one, self._starter), self._starter) for one in lineups]
        except Exception as fault:  # Then it asks again.
            log_without_message(f"Working out an amount for {start.slot.key}", fault)
            return most
        return max(most, *(cost for cost in costs if cost is not None))

    async def _note_moved(self, outlook: Outlook) -> None:
        """A report whose time to start was over before anybody here knew its date. Later it would
        look as if the app had been off."""
        late = {
            event.id: start
            for start in outlook.missed()
            if (event := start.slot.event)
            and start.after is None
            and event.report_at > outlook.now
            and event.created_at < start.slot.window.ends
        }
        for number in late.keys() - self._too_late:
            start = late[number]
            if self._last_look and start.slot.window.ends <= self._last_look:
                text = "The report was moved to an earlier time when it was too late to start"
                await self._note(outlook, start, InTheWay(NotStarted.MOVED, text))
        self._too_late, self._last_look = frozenset(late), outlook.now

    async def _note(self, outlook: Outlook, start: Start, reason: InTheWay) -> None:
        """Only what is new, because it is tried again every few minutes. A fault in here does not
        hold up the others either."""
        last = outlook.in_the_way(start)
        if last and (last.reason, last.agree_usd) == (reason.reason, reason.agree_usd):
            return
        slot = start.slot
        try:
            async with self._sessions.begin() as session:
                session.add(
                    StartNote(
                        company_id=slot.company.id,
                        lineup_id=start.lineup_id,
                        event_id=slot.event.id if slot.event else None,
                        week=slot.week,
                        reason=reason.reason,
                        text=str(reason),
                        agree_usd=reason.agree_usd,
                    )
                )
        except Exception as fault:
            log_without_message(f"Noting what is in the way of {slot.key}", fault)
