"""The tests of new versions: each beside the team that it was made from.

Pure calculation that takes a while, so run it in a thread. See docs/specs/045-test-an-idea.md.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.lab.counting import LeftOut, first_to_lock, judge_forecasts
from stockme.lab.made_from import MadeFrom, load_made_from
from stockme.lab.records import LINEUPS, Records, Version
from stockme.lab.summaries import Duel, compare_versions
from stockme.models import DecidedVersion, Lineup, VersionDecision


@dataclass(frozen=True, slots=True)
class NewVersion:
    """A team with an instruction, whatever it has been asked so far."""

    lineup_id: int
    name: str
    made_from: MadeFrom
    made_up: bool
    decision: VersionDecision
    decided_at: datetime | None


@dataclass(frozen=True, slots=True)
class Trial:
    """The new version is the first of the duel, and its old team the second."""

    new: NewVersion
    duel: Duel
    waiting: int  # Questions that both have answered since, and that have no result yet.


async def load_new_versions(session: AsyncSession) -> list[NewVersion]:
    """Those still open come first, then the kept ones, and always the newest first."""
    rows = await session.execute(
        select(Lineup.id, Lineup.name, LINEUPS.c.made_up)
        .join(LINEUPS, LINEUPS.c.lineup_id == Lineup.id)
        .where(Lineup.based_on_id.is_not(None))
        .order_by(Lineup.id.desc())
    )
    found = rows.all()
    made_from = await load_made_from(session, [row.id for row in found])
    decided = await load_decisions(session)
    open_ = (VersionDecision.OPEN, None)
    versions = [
        NewVersion(row.id, row.name, made_from[row.id], row.made_up, *decided.get(row.id, open_))
        for row in found
    ]
    order = [VersionDecision.OPEN, VersionDecision.KEEP, VersionDecision.DROP]
    return sorted(versions, key=lambda one: order.index(one.decision))


async def load_decisions(
    session: AsyncSession,
) -> dict[int, tuple[VersionDecision, datetime | None]]:
    rows = await session.execute(
        select(DecidedVersion)
        .ext(distinct_on(DecidedVersion.lineup_id))
        .order_by(DecidedVersion.lineup_id, DecidedVersion.id.desc())
    )
    return {one.lineup_id: (VersionDecision(one.decision), one.decided_at) for (one,) in rows}


async def load_dropped(session: AsyncSession) -> set[int]:
    """The teams that the owner dropped at the end of their test."""
    decided = await load_decisions(session)
    return {lineup_id for lineup_id, (what, _) in decided.items() if what is VersionDecision.DROP}


def pair_of(records: Records, new: NewVersion, prompt_version: str) -> tuple[Version, Version]:
    """Both with the wording of the prompts that the new one was last asked with, because another
    wording is another version. `prompt_version` is for one that has not been asked at all."""
    latest = next((v for v in records.versions if v.lineup_id == new.lineup_id), None)
    wording = latest.prompt_version if latest else prompt_version

    def version(lineup_id: int, name: str) -> Version:
        known = (v for v in records.versions if v.lineup_id == lineup_id)
        nothing = Version(lineup_id, name, wording, runs=0, cost_usd=Decimal(0))
        return next((v for v in known if v.prompt_version == wording), nothing)

    old = new.made_from
    return version(new.lineup_id, new.name), version(old.lineup_id, old.lineup_name)


def judge_trials(
    records: Records, versions: Sequence[NewVersion], prompt_version: str
) -> list[Trial]:
    """The records need to say what was read."""
    trials = []
    for new in versions:
        one, two = pair_of(records, new, prompt_version)
        duel = compare_versions(records, one, two)
        waiting = _count_waiting(records, one, two, new.made_from.saved_at)
        trials.append(Trial(new, duel, waiting))
    return trials


def _count_waiting(records: Records, one: Version, two: Version, saved_at: datetime) -> int:
    first = first_to_lock(records.forecasts)
    waiting: dict[str, set[int]] = {one.key: set(), two.key: set()}
    for forecast, judged in judge_forecasts(records):
        if (
            forecast.version in waiting
            and forecast.id in first
            and forecast.locked_at > saved_at
            and judged in (LeftOut.NOT_REPORTED_YET, LeftOut.RESULT_MISSING)
        ):
            waiting[forecast.version].add(forecast.event_id)
    return len(waiting[one.key] & waiting[two.key])
