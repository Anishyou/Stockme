"""What the owner adds to the prompts of a team, as saved with a version of it.

An instruction only ever comes from a saved lineup, and into one only by api/ideas.py. See
docs/specs/045-test-an-idea.md.
"""

import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.models import Lineup, LineupAgent, Role

# Whom an instruction or an idea is for if it is for more than one role.
WHOLE_TEAM = "team"
LONGEST = 600  # Characters. It is one thing to watch for, and is paid for with each call.


@dataclass(frozen=True)
class Instruction:
    agent: str  # A role, or WHOLE_TEAM.
    text: str


def read_instructions(stored: Iterable[Mapping[str, str]]) -> tuple[Instruction, ...]:
    """As a lineup keeps them, the oldest first."""
    return tuple(Instruction(one["agent"], one["text"]) for one in stored)


def told_to(role: Role, instructions: Iterable[Instruction]) -> tuple[str, ...]:
    return tuple(one.text for one in instructions if one.agent in (role, WHOLE_TEAM))


def one_plain_line(text: str) -> str:
    """Raises ValueError for anything that the owner could not see on the screen."""
    if any(unicodedata.category(letter)[0] == "C" or letter in "\u2028\u2029" for letter in text):
        raise ValueError("write it in one line, without control or invisible characters")
    return text


@dataclass(frozen=True)
class SavedTeam:
    """A lineup as it was saved, for whoever only knows its number."""

    id: int
    name: str
    agents: Sequence[tuple[Role, str]]
    instructions: tuple[Instruction, ...]


async def load_team(session: AsyncSession, lineup_id: int) -> SavedTeam | None:
    lineup = await session.get(Lineup, lineup_id)
    if lineup is None:
        return None
    agents = await session.execute(
        select(LineupAgent.role, LineupAgent.model)
        .where(LineupAgent.lineup_id == lineup_id)
        .order_by(LineupAgent.position)
    )
    return SavedTeam(
        lineup.id,
        lineup.name,
        [(Role(role), model) for role, model in agents],
        read_instructions(lineup.instructions),
    )
