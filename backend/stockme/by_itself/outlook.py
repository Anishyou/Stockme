"""What should start by itself, what has, and what was missed. Worked out from what is stored: the
reports, the trading days, the switch and the runs."""

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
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
class ByHand:
    """The owner started this one, and it ended without a forecast. It is not started again."""

    slot: Slot
    run: PastRun
    one_model: bool


NO_FORECAST = (RunStatus.FAILED, RunStatus.CANCELLED)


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
        return [one for one in self._left() if isinstance(one, Start) and self._has_time(one.slot)]

    def missed(self) -> list[Start]:
        return [
            one for one in self._left() if isinstance(one, Start) and not self._has_time(one.slot)
        ]

    def by_hand(self) -> list[ByHand]:
        return [one for one in self._left() if isinstance(one, ByHand)]

    def try_until(self) -> dict[int, datetime]:
        """The runs of teams without a forecast, while there is time for one by hand."""
        found: dict[int, datetime] = {}
        for slot in filter(self._has_time, self.slots):
            of_lineup = defaultdict(list)
            for run in self.runs.get(slot.key, ()):
                of_lineup[run.lineup_id].append(run)
            for runs in of_lineup.values():
                if all(run.status in NO_FORECAST for run in runs):
                    found |= dict.fromkeys((run.id for run in runs), slot.window.ends)
        return found

    def _has_time(self, slot: Slot) -> bool:
        return slot.window.ends > self.now

    def _left(self) -> Iterator[Start | ByHand]:
        for slot in self.slots:
            time = self.switch.now if self._has_time(slot) else self.switch.at(slot.window.ends)
            if time and (left := self._left_of(slot, time)):
                yield left

    def _left_of(self, slot: Slot, time: Time) -> Start | ByHand | None:
        runs = self.runs.get(slot.key, ())
        # An earlier team has had this one. Two would only be there to choose from.
        if any(run.by_itself and run.started_at < time.since for run in runs):
            return None
        of_team = [run for run in runs if run.lineup_id == time.team]
        if not of_team:
            return Start(slot, time, time.team)
        if not any(run.by_itself for run in of_team):
            # The owner decides about this one, and about the rest of it as well.
            return _without_forecast(slot, of_team, one_model=False)
        first = next((run for run in of_team if run.by_itself and run.locked), None)
        if first is None or time.alone is None:
            return None
        if of_alone := [run for run in runs if run.lineup_id == time.alone]:
            return _without_forecast(slot, of_alone, one_model=True)
        return Start(slot, time, time.alone, first)

    def last_note(self, start: Start) -> StartNote | None:
        """Only from this window: a report can have moved."""
        window = start.slot.window
        for note in reversed(self.notes.get(start.slot.key, ())):
            # That it was moved is noted after the end. Before it, there was time again.
            since = window.ends if note.reason == NotStarted.MOVED else window.opens
            if note.lineup_id == start.lineup_id and note.noted_at >= since:
                return note
        return None

    def in_the_way(self, start: Start) -> StartNote | None:
        """What it met when it was tried last, unless the owner has agreed to an amount since."""
        note = self.last_note(start)
        return note if note and note.noted_at >= start.time.agreed_at else None

    def expected(self, team: int) -> list[Slot]:
        """What this team would get within seven days if it were switched on now."""
        return [
            slot
            for slot in self.slots
            if self._has_time(slot)
            and slot.window.opens < self.now + WEEK
            and not any(
                run.by_itself or run.lineup_id == team for run in self.runs.get(slot.key, ())
            )
        ]


def _without_forecast(slot: Slot, runs: Sequence[PastRun], *, one_model: bool) -> ByHand | None:
    if any(run.by_itself or run.status not in NO_FORECAST for run in runs):
        return None
    return ByHand(slot, runs[-1], one_model)


def why(start: Start, note: StartNote | None) -> NotStarted | Unnoted:
    """Why this one was missed. A note says what it met at the last try, and nobody knows
    whether that was still so at the end."""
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
