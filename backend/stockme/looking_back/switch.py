"""Whether new results are looked back on by themselves. Off until the owner switches it on."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.models import LookBackSwitch


@dataclass(frozen=True)
class Switch:
    is_on: bool
    model: str | None  # The last one chosen, also while it is off.
    since: datetime | None  # Only results recorded after this are covered.


async def read(session: AsyncSession) -> Switch:
    newest = await session.scalar(
        select(LookBackSwitch).order_by(LookBackSwitch.id.desc()).limit(1)
    )
    if newest is None or not newest.is_on:
        return Switch(is_on=False, model=newest.model if newest else None, since=None)
    # Another model does not begin a new time, and must not leave out what came meanwhile.
    last_off = select(func.coalesce(func.max(LookBackSwitch.id), 0)).where(~LookBackSwitch.is_on)
    since = await session.scalar(
        select(func.min(LookBackSwitch.set_at)).where(
            LookBackSwitch.id > last_off.scalar_subquery()
        )
    )
    return Switch(is_on=True, model=newest.model, since=since)
