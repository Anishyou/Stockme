"""Whether new results are looked back on by themselves. Off until the owner switches it on."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from itertools import pairwise

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.models import LookBackSwitch
from stockme.providers import is_fake


@dataclass(frozen=True)
class Switch:
    is_on: bool
    model: str | None  # The last one chosen, also while it is off.
    since: datetime | None  # Only results recorded after this are covered.
    at_most_usd: Decimal | None  # What the owner agreed to spend on each one.


async def read(session: AsyncSession) -> Switch:
    last_off = select(func.coalesce(func.max(LookBackSwitch.id), 0)).where(~LookBackSwitch.is_on)
    on = (
        await session.scalars(
            select(LookBackSwitch)
            .where(LookBackSwitch.id > last_off.scalar_subquery())
            .order_by(LookBackSwitch.id)
        )
    ).all()
    if on:
        return Switch(True, on[-1].model, _begin(on), on[-1].at_most_usd)
    newest = await session.scalar(
        select(LookBackSwitch).order_by(LookBackSwitch.id.desc()).limit(1)
    )
    return Switch(False, newest.model if newest else None, since=None, at_most_usd=None)


def _begin(on: Sequence[LookBackSwitch]) -> datetime:
    """Another model does not begin a new time, and must not leave out what came meanwhile. But
    whoever goes from a free one to one that costs money has not agreed to pay for earlier
    results."""
    begin = on[0].set_at
    for before, after in pairwise(on):
        if is_fake(before.model) and not is_fake(after.model):
            begin = after.set_at
    return begin
