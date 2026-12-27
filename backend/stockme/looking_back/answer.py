"""Reading what the agent that looks back sends."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from stockme.forecasting.answers import BadAnswer, Text, parse
from stockme.forecasting.instructions import WHOLE_TEAM, clean_line
from stockme.lab.counting import Call
from stockme.looking_back.causes import CAUSES
from stockme.looking_back.material import KnownClaim, Material
from stockme.models import Cause

# Far beyond four sentences. Whoever writes more has not understood what was asked for.
LONGEST_EXPLANATION = 3000
MOST_POINTS = 10

Word = Annotated[str, StringConstraints(strip_whitespace=True)]


class _Point(BaseModel):
    text: Text
    source: Word


class _Idea(BaseModel):
    change: Text
    agent: Word
    effect: Text


class _LookBack(BaseModel):
    explanation: Annotated[Text, Field(max_length=LONGEST_EXPLANATION)]
    cause: Cause
    points: list[_Point]
    ideas: list[_Idea] = []


@dataclass(frozen=True)
class Idea:
    change: str
    agent: str
    effect: str


@dataclass(frozen=True)
class Explanation:
    text: str
    cause: Cause
    points: Sequence[Mapping[str, str | None]]  # As they are stored, with their sources.
    dropped: int
    idea: Idea | None


def read_answer(text: str, material: Material) -> Explanation:
    answer = parse(_LookBack, text)
    if answer.cause not in CAUSES[material.call]:
        raise BadAnswer
    sources = _sources(material)
    kept = [
        {"text": point.text, **sources[point.source]}
        for point in answer.points
        if point.source in sources
    ][:MOST_POINTS]
    return Explanation(
        text=answer.explanation,
        cause=answer.cause,
        points=kept,
        dropped=len(answer.points) - len(kept),
        idea=_idea(answer.ideas, material) if material.call is Call.WRONG else None,
    )


def _idea(ideas: Sequence[_Idea], material: Material) -> Idea | None:
    """Only the first. One for an agent that the team does not have is no use. It can become an
    instruction, so the owner has to see all that it holds."""
    if not ideas or ideas[0].agent not in {*material.roles, WHOLE_TEAM}:
        return None
    change, effect = clean_line(ideas[0].change), clean_line(ideas[0].effect)
    return Idea(change, ideas[0].agent, effect) if change and effect else None


def _sources(material: Material) -> dict[str, dict[str, str | None]]:
    """What a point rests on, written out, so that the page can show it whatever happens to the
    stored documents later."""

    def write(name: str, kind: str, claim: KnownClaim | None = None) -> dict[str, str | None]:
        document = claim.document if claim else documents[name]
        return {
            "source": name,
            "kind": kind,
            "role": claim.role if claim else None,
            "claim": claim.text if claim else None,
            "title": document.title,
            "url": document.url,
            "published_at": document.published_at.isoformat(),
        }

    documents = {document.name: document for document in (*material.known, *material.later)}
    return {
        **{claim.name: write(claim.name, "claim", claim) for claim in material.claims},
        **{document.name: write(document.name, "known") for document in material.known},
        **{document.name: write(document.name, "later") for document in material.later},
    }
