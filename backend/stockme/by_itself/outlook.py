"""What should start by itself, what has, and what was missed. Worked out from what is stored: the
reports, the trading days, the switch and the runs."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from stockme.by_itself import switch
from stockme.by_itself.switch import Switch, Time
from stockme.by_itself.windows import ROOM_TO_WORK, WEEK, Window, before_report, weeks
from stockme.db import database_clock
from stockme.models import (
    Company,
    EarningsEvent,
    Forecast,
    Horizon,
    LevelKind,
    NotStarted,
    PriceQuestion,
    Run,
    RunStatus,
    StartNote,
    SubjectKind,
)
from stockme.questions.calendar import EXCHANGES

DIARY = 5 * WEEK  # How far it goes back.

# The company, and the number of the report or the last session of the week.
type Key = tuple[int, int | date | None]


class Unnoted(StrEnum):
    """Why nothing has started, if nobody wrote it down at the time."""

    NOT_RUNNING = "not_running"
    ADDED_LATE = "added_late"


@dataclass(frozen=True)
class Slot:
    """One report, or one company in one week. It gets one team at most."""

    company: Company
    window: Window
    event: EarningsEvent | None = None
    week: date | None = None  # Its last session.

    @property
    def key(self) -> Key:
        return self.company.id, self.event.id if self.event else self.week


@dataclass(frozen=True)
class PastRun:
    id: int
    subject_id: int
    lineup_id: int
    by_itself: bool
    status: RunStatus
    started_at: datetime
    locked: bool


@dataclass(frozen=True)
class Start:
    """One run that is still to come, or never came."""

    slot: Slot
    time: Time
    lineup_id: int
    after: PastRun | None = None  # The run of the team, for one model alone.


@dataclass(frozen=True)
class Outlook:
    kind: SubjectKind
    now: datetime
    switch: Switch
    slots: Sequence[Slot]  # In the order in which their time ends.
    runs: Mapping[Key, Sequence[PastRun]] = field(repr=False)
    notes: Mapping[Key, Sequence[StartNote]] = field(repr=False)

    def coming(self) -> list[Start]:
        """What will start, or would by now if nothing were in the way."""
        time = self.switch.now
        ahead = [slot for slot in self.slots if slot.window.ends > self.now]
        found = [self._left(slot, time) for slot in ahead] if time else []
        return [start for start in found if start]

    def missed(self) -> list[Start]:
        found = [
            self._left(slot, time)
            for slot in self.slots
            if slot.window.ends <= self.now and (time := self.switch.at(slot.window.ends))
        ]
        return [start for start in found if start]

    def _left(self, slot: Slot, time: Time) -> Start | None:
        runs = self.runs.get(slot.key, ())
        # An earlier team has had this one. Two would only be there to choose from.
        if any(run.by_itself and run.started_at < time.since for run in runs):
            return None
        of_team = [run for run in runs if run.lineup_id == time.team]
        if not of_team:
            return Start(slot, time, time.team)
        if time.alone is None or any(run.lineup_id == time.alone for run in runs):
            return None
        # After a run by hand, the owner decides about the rest as well.
        first = next((run for run in of_team if run.by_itself and run.locked), None)
        return Start(slot, time, time.alone, first) if first else None

    def last_note(self, start: Start) -> StartNote | None:
        """Only from this window: a report can have moved."""
        for note in reversed(self.notes.get(start.slot.key, ())):
            if note.lineup_id == start.lineup_id and note.noted_at >= start.slot.window.opens:
                return note
        return None

    def in_the_way(self, start: Start) -> StartNote | None:
        """What it met when it was tried last, unless the owner has agreed to an amount since."""
        note = self.last_note(start)
        return note if note and note.noted_at >= start.time.agreed_at else None

    def expected(self, team: int) -> int:
        """How many questions this team would get within seven days if it were switched on now."""
        return sum(
            slot.window.ends > self.now
            and slot.window.opens < self.now + WEEK
            and not any(
                run.by_itself or run.lineup_id == team for run in self.runs.get(slot.key, ())
            )
            for slot in self.slots
        )


def why(start: Start, note: StartNote | None) -> NotStarted | Unnoted:
    """Why this one was missed."""
    if note:
        return NotStarted(note.reason)
    event = start.slot.event
    late = event is not None and event.created_at >= start.slot.window.ends
    return Unnoted.ADDED_LATE if late else Unnoted.NOT_RUNNING


async def read(session: AsyncSession, kind: SubjectKind) -> Outlook:
    """The session has to look at one moment."""
    now = await database_clock(session)
    is_price = kind is SubjectKind.PRICE
    slots = await (_weeks(session, now) if is_price else _reports(session, now))
    return Outlook(
        kind,
        now,
        await switch.read(session, kind),
        sorted(slots, key=lambda slot: (slot.window.ends, slot.company.name, slot.company.id)),
        await (_runs_of_weeks(session, slots) if is_price else _runs_of_reports(session, slots)),
        await _notes(session, now),
    )


async def _reports(session: AsyncSession, now: datetime) -> list[Slot]:
    events = await session.scalars(
        select(EarningsEvent)
        .where(EarningsEvent.report_at > now - DIARY)
        .options(joinedload(EarningsEvent.company))
    )
    return [Slot(event.company, before_report(event.report_at), event) for event in events]


async def _weeks(session: AsyncSession, now: datetime) -> list[Slot]:
    companies = (await session.scalars(select(Company))).all()
    return [
        Slot(company, window, week=week)
        for country, exchange in EXCHANGES.items()
        for week, window in weeks(exchange, now - DIARY, now + WEEK)
        for company in companies
        if company.country == country and company.created_at < window.ends
    ]


_RUN = (
    Run.id,
    Run.event_id,
    Run.lineup_id,
    Run.by_itself,
    Run.status,
    Run.started_at,
    select(Forecast.id).where(Forecast.run_id == Run.id).exists().label("locked"),
)


def _past_run(row: Any) -> PastRun:
    return PastRun(
        row.id,
        row.event_id,
        row.lineup_id,
        row.by_itself,
        RunStatus(row.status),
        row.started_at,
        row.locked,
    )


async def _runs_of_reports(
    session: AsyncSession, slots: Sequence[Slot]
) -> dict[Key, list[PastRun]]:
    keys = {slot.event.id: slot.key for slot in slots if slot.event}
    found = defaultdict(list)
    for row in await session.execute(select(*_RUN).where(Run.event_id.in_(keys)).order_by(Run.id)):
        found[keys[row.event_id]].append(_past_run(row))
    return found


async def _runs_of_weeks(session: AsyncSession, slots: Sequence[Slot]) -> dict[Key, list[PastRun]]:
    """Those about the same question as here, whoever asked it. A close that is corrected later
    makes another question of it, but the week still has its run."""
    if not slots:
        return {}
    q = PriceQuestion
    rows = await session.execute(
        select(q.company_id, *_RUN)
        .join(q, q.id == Run.event_id)
        .where(
            q.horizon == Horizon.WEEK,
            q.level_kind == LevelKind.LAST_CLOSE,
            Run.started_at >= min(slot.window.opens for slot in slots),
        )
        .order_by(Run.id)
    )
    of_company = defaultdict(list)
    for row in rows:
        of_company[row.company_id].append(_past_run(row))
    return {
        slot.key: [
            run
            for run in of_company[slot.company.id]
            if slot.window.opens <= run.started_at < slot.window.ends + ROOM_TO_WORK
        ]
        for slot in slots
    }


async def _notes(session: AsyncSession, now: datetime) -> dict[Key, list[StartNote]]:
    found = defaultdict(list)
    for note in await session.scalars(
        select(StartNote)
        .where(StartNote.noted_at > now - DIARY - WEEK)  # Before the window has ended.
        .order_by(StartNote.id)
    ):
        found[note.company_id, note.event_id or note.week].append(note)
    return found
