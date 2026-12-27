"""What the owner adds to the prompts of a team, as saved with a version of it.

An instruction only ever comes from a saved lineup, and into one only by api/ideas.py. See
docs/specs/045-test-an-idea.md.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.models import Lineup, LineupAgent, Role

# Whom an instruction or an idea is for if it is for more than one role.
WHOLE_TEAM = "team"
LONGEST = 600  # Characters. It is one thing to watch for, and is paid for with each call.

# Line breaks, spaces other than the plain one, and letters that look like a space.
_BLANK = re.compile(
    "(?: *[\t-\r\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"
    "\u115f\u1160\u2800\u3164\uffa0\U00013441\U00013442])+ *"
)
# What Unicode calls Default_Ignorable_Code_Point, as far as its category does not say so, and two
# that stand for something that is not there: an object and the head of a note.
_UNSEEN = re.compile(
    "[\u034f\u17b4\u17b5\u180b-\u180d\u180f\ufe00-\ufe0f\ufffc\U0001d159\U000e0100-\U000e01ef]"
)
_BRACKETS = re.compile("[<>\ufe64\ufe65\uff1c\uff1e]{3,}")


@dataclass(frozen=True)
class Instruction:
    agent: str  # A role, or WHOLE_TEAM.
    text: str


def read_instructions(stored: Iterable[Mapping[str, str]]) -> tuple[Instruction, ...]:
    """As a lineup keeps them, the oldest first."""
    return tuple(Instruction(one["agent"], one["text"]) for one in stored)


def told_to(role: Role, instructions: Iterable[Instruction]) -> tuple[str, ...]:
    return tuple(one.text for one in instructions if one.agent in (role, WHOLE_TEAM))


def clean_line(text: str) -> str:
    """Only what can be seen, in one line: letters, digits, punctuation, symbols and plain spaces,
    and marks that stand on a letter. Three < or > in a row become two, so that `fence` never has
    to change an instruction. frontend/src/lookback/instruction.ts does the same."""
    text = _BLANK.sub(" ", text)
    text = "".join(one for one in _UNSEEN.sub("", text) if unicodedata.category(one)[0] != "C")
    kinds = [unicodedata.category(one)[0] for one in text]
    text = "".join(
        one
        for one, kind, before in zip(text, kinds, ["", *kinds], strict=False)
        if kind != "M" or before == "L"
    )
    return _BRACKETS.sub(lambda found: found[0][:2], text).strip(" ")


def one_plain_line(text: str) -> str:
    """Raises ValueError for anything that the owner could not see on the screen."""
    if text != clean_line(text):
        raise ValueError(
            "write it in one line, without control or invisible characters, and without three < "
            "or > in a row"
        )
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
