"""Whether forecasts start by themselves, and with whom. Off until the owner switches it on."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.models import ForecastSwitch, SubjectKind


@dataclass(frozen=True)
class Time:
    """As long as the same agents were switched on. A new amount does not begin a new one."""

    since: datetime
    until: datetime | None  # None: it is on.
    team: int
    alone: int | None
    at_most_usd: Decimal | None  # The latest one. None: all models are fake.
    agreed_at: datetime


@dataclass(frozen=True)
class Switch:
    times: Sequence[Time]
    team: int | None  # The last ones chosen, also while it is off.
    alone: int | None
    number: int | None  # Of the last press, whatever it was.

    @property
    def now(self) -> Time | None:
        return self.times[-1] if self.times and self.times[-1].until is None else None

    def at(self, moment: datetime) -> Time | None:
        for time in self.times:
            if time.since < moment and (time.until is None or moment < time.until):
                return time
        return None


async def read(session: AsyncSession, kind: SubjectKind) -> Switch:
    rows = select(ForecastSwitch).filter_by(kind=kind).order_by(ForecastSwitch.id)
    switched = (await session.scalars(rows)).all()
    if not switched:
        return Switch([], team=None, alone=None, number=None)
    last = switched[-1]
    return Switch(_times(switched), last.lineup_id, last.alone_id, last.id)


def _times(rows: Iterable[ForecastSwitch]) -> list[Time]:
    times: list[Time] = []
    for row in rows:
        now = times[-1] if times and times[-1].until is None else None
        if now and row.is_on and (now.team, now.alone) == (row.lineup_id, row.alone_id):
            times[-1] = replace(now, at_most_usd=row.at_most_usd, agreed_at=row.set_at)
            continue
        if now:
            times[-1] = replace(now, until=row.set_at)
        if row.is_on:
            times.append(
                Time(row.set_at, None, row.lineup_id, row.alone_id, row.at_most_usd, row.set_at)
            )
    return times
