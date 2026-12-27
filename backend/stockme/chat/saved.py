"""Choosing a saved team by its number, as in "SAP with team 12".

This part of a message is read before everything else and taken out. What is left goes the usual
way, where every word of it still has to be understood.
"""

import re

from stockme.api.schemas import LineupAgentIn, LineupIn
from stockme.chat.lineup import MOST_AGENTS, NAMES
from stockme.chat.phrases import count, listed
from stockme.chat.understand import Refused, Wishes
from stockme.forecasting.instructions import WHOLE_TEAM, Instruction, SavedTeam
from stockme.models import Role

TEAM = r"(?:the\s+)?(?:team|version)\s+(?P<number>\d{1,9})"
SHAPES = [
    # "Use team 12", "team 12 for SAP in a month".
    re.compile(
        rf"\s*(?:please\s+)?(?:(?:use|take|choose|try|with|go with|switch to)\s+)?{TEAM}"
        r"(?:\s+(?:for|on|about)\s+(?P<rest>.+)|(?:\s+please)?[\s.!]*)",
        re.IGNORECASE | re.DOTALL,
    ),
    # "Research SAP with team 12".
    re.compile(
        rf"(?P<rest>.+?),?\s+(?:with|using|use|by)\s+{TEAM}[\s.!]*", re.IGNORECASE | re.DOTALL
    ),
]
LARGEST_ID = 2**31 - 1


def take_team(message: str) -> tuple[str, int | None]:
    """The message without it, and the number. Whatever has another shape stays as it is."""
    for shape in SHAPES:
        if found := shape.fullmatch(message):
            number = int(found["number"])
            if not 0 < number <= LARGEST_ID:
                break
            return found["rest"] or "", number
    return message, None


def draft_of(team: SavedTeam | None, number: int, wishes: Wishes) -> LineupIn:
    """Its agents as they were saved. Raises Refused."""
    if team is None:
        raise Refused(f"There is no team {number}.")
    if wishes.changes or wishes.models or wishes.nobody_else:
        raise Refused(
            f"Team {number} stays as it was saved. Choose it first, and then say what to change."
        )
    if len(team.agents) > MOST_AGENTS:
        raise Refused(f"Team {number} has more agents than I can draft.")
    agents = [LineupAgentIn.model_construct(role=role, model=model) for role, model in team.agents]
    return LineupIn.model_construct(name=team.name, agents=agents)


def describe_instructions(instructions: tuple[Instruction, ...]) -> str:
    whom = listed(
        dict.fromkeys(
            "the whole team" if one.agent == WHOLE_TEAM else f"the {NAMES[Role(one.agent)]}s"
            for one in instructions
        )
    )
    return f"{count(len(instructions), 'instruction')} of yours for {whom}"
