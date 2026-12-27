"""What the runs of two forecasts read, so that nobody is called better for having read more.

Documents can be long, so only those of runs that are really compared are looked at.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace

from sqlalchemy import Date, case, func, literal, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.lab.counting import answered_before, first_to_lock
from stockme.lab.records import LockedForecast, Records
from stockme.models import ReportMark, RunDocument

# What a prompt shows of each document, whatever its place in the list: also the past share prices,
# which are one of them. The names D1, D2 and so on are left out, because they only tell the place.
_ONE_DOCUMENT = func.md5(
    func.concat_ws(
        func.chr(31),
        RunDocument.title,
        RunDocument.url,
        func.timezone("UTC", RunDocument.published_at).cast(Date),
        RunDocument.text,
        # Nothing is added for any other document.
        case((RunDocument.report == ReportMark.EARLIER, ReportMark.EARLIER)),
    )
)
_ALL_DOCUMENTS = func.md5(
    func.string_agg(_ONE_DOCUMENT, aggregate_order_by(literal(""), _ONE_DOCUMENT))
)


def read_the_same(one: LockedForecast, two: LockedForecast) -> bool:
    """What is not known is not the same."""
    return one.read is not None and one.read == two.read


def compared_runs(records: Records, version: str, others: Collection[str]) -> set[int]:
    """The runs behind each pair of scored forecasts for which the documents still decide."""
    first = first_to_lock(records.forecasts)
    again = answered_before(records.forecasts)
    by_version: dict[str, dict[int, LockedForecast]] = {}
    for forecast in records.forecasts:
        if (
            forecast.id in first
            and forecast.locked_in_time
            and not forecast.time_disputed
            and forecast.event_id in records.results
            and forecast.version in {version, *others}
        ):
            by_version.setdefault(forecast.version, {})[forecast.event_id] = forecast
    own = by_version.pop(version, {})
    runs = set()
    for theirs in by_version.values():
        for event_id in own.keys() & theirs.keys():
            one, two = own[event_id], theirs[event_id]
            alike = one.asked == two.asked and one.bells == two.bells
            if alike and not again & {one.id, two.id}:
                runs |= {one.run_id, two.run_id}
    return runs


async def load_fingerprints(session: AsyncSession, runs: Collection[int]) -> Mapping[int, str]:
    """Of all documents that each run read. A run without any is missing."""
    rows = await session.execute(
        select(RunDocument.run_id, _ALL_DOCUMENTS)
        .where(RunDocument.run_id.in_(runs))
        .group_by(RunDocument.run_id)
    )
    return {run_id: fingerprint for run_id, fingerprint in rows}


async def with_readings(
    session: AsyncSession, several: Sequence[Records], runs: Collection[int]
) -> list[Records]:
    """With a fingerprint of the documents of these runs, in one query, or none without a run."""
    if not runs:
        return list(several)
    read = await load_fingerprints(session, runs)
    return [
        replace(records, forecasts=[replace(f, read=read.get(f.run_id)) for f in records.forecasts])
        for records in several
    ]
