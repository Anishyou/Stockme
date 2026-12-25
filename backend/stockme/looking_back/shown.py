"""Which look back of a forecast is shown and counted, and which ones are over."""

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.looking_back.candidates import AnyResult
from stockme.models import LookBack, LookBackStatus, PriceResult
from stockme.providers import Fake, split_model


@dataclass(frozen=True, slots=True)
class Shown:
    running: LookBack | None
    # The newest finished one about the result that counts now. One by a real model goes first:
    # an answer that was made up to try things out must not take its place.
    newest: LookBack | None
    failed: LookBack | None  # Only if nothing newer about this result is running or finished.
    earlier: Sequence[LookBack]  # The other finished ones, newest first.


def is_made_up(look_back: LookBack) -> bool:
    return split_model(look_back.model)[0] == Fake.name


def is_about(look_back: LookBack, result: AnyResult | None) -> bool:
    if result is None:
        return False
    if isinstance(result, PriceResult):
        return look_back.price_result_id == result.id
    return look_back.result_id == result.id


async def load_look_backs(
    session: AsyncSession, forecasts: Collection[int] | None = None
) -> dict[int, list[LookBack]]:
    """All of these forecasts, or of every forecast, by forecast and newest first."""
    query = select(LookBack).order_by(LookBack.id.desc())
    if forecasts is not None:
        query = query.where(LookBack.forecast_id.in_(forecasts))
    found: defaultdict[int, list[LookBack]] = defaultdict(list)
    for look_back in await session.scalars(query):
        found[look_back.forecast_id].append(look_back)
    return dict(found)


def choose_shown(look_backs: Sequence[LookBack], result: AnyResult | None) -> Shown:
    """Of one forecast, newest first."""
    done = [one for one in look_backs if one.status == LookBackStatus.DONE]
    about_now = [one for one in done if is_about(one, result)]
    real = [one for one in about_now if not is_made_up(one)]
    newest = next(iter(real or about_now), None)
    latest = look_backs[0] if look_backs else None
    has_failed = latest is not None and latest.status == LookBackStatus.FAILED
    return Shown(
        running=next((one for one in look_backs if one.status == LookBackStatus.RUNNING), None),
        newest=newest,
        failed=latest if latest and has_failed and is_about(latest, result) else None,
        earlier=[one for one in done if one is not newest],
    )
