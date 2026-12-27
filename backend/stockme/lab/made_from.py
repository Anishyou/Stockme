"""Which team a new version was made from. It names the look back behind it, which nothing that
works for agents may know."""

from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from stockme.forecasting.instructions import Instruction, read_instructions
from stockme.models import Lineup


@dataclass(frozen=True)
class MadeFrom:
    """Where a new version of a team comes from, and all that its owner adds to the prompts."""

    lineup_id: int  # Of the team that it was made from.
    lineup_name: str
    instructions: tuple[Instruction, ...]  # The last one is what the two differ in.
    look_back_id: int  # Of the idea behind it.
    expected_effect: str
    saved_at: datetime
    ancestors: frozenset[int]  # That team, the one behind it, and so on.


async def load_made_from(session: AsyncSession, lineup_ids: Collection[int]) -> dict[int, MadeFrom]:
    """Only of those that are a new version of another team."""
    new, old = aliased(Lineup), aliased(Lineup)
    rows = await session.execute(
        select(new, old.name).join(old, old.id == new.based_on_id).where(new.id.in_(lineup_ids))
    )
    steps = await session.execute(
        select(Lineup.id, Lineup.based_on_id).where(Lineup.based_on_id.is_not(None))
    )
    behind = {lineup_id: old_id for lineup_id, old_id in steps if old_id is not None}
    return {
        lineup.id: MadeFrom(
            lineup_id=lineup.based_on_id or 0,  # Never empty here, as the next two.
            lineup_name=name,
            instructions=read_instructions(lineup.instructions),
            look_back_id=lineup.look_back_id or 0,
            expected_effect=lineup.expected_effect or "",
            saved_at=lineup.created_at,
            ancestors=frozenset(_ancestors(lineup.id, behind)),
        )
        for lineup, name in rows
    }


def _ancestors(lineup_id: int, behind: Mapping[int, int]) -> Iterator[int]:
    """It ends, because a team is only ever made from one that was there before."""
    while lineup_id in behind:
        lineup_id = behind[lineup_id]
        yield lineup_id
