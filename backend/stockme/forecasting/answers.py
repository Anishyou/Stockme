"""Reading what a model sends back. A schema was asked for, but not every endpoint keeps to it."""

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, ValidationError

from stockme.forecasting.plan import Claim
from stockme.models import Question, Role

CODE_BLOCK = re.compile(r"\s*```(?:json)?\s*(.*?)\s*```\s*", re.DOTALL)
FOUR_PLACES = Decimal("0.0001")


class BadAnswer(Exception):
    """Not the JSON that was asked for."""


def storable(text: str) -> str:
    """Without the two things that Postgres cannot hold: NUL and halves of a character pair."""
    return text.replace("\x00", "").encode("utf-8", "replace").decode()


Text = Annotated[
    str,
    AfterValidator(storable),
    AfterValidator(str.strip),
    AfterValidator(lambda text: text or _refuse_blank()),
]
Chance = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]


def _refuse_blank() -> str:
    raise ValueError("is blank")


class _Claim(BaseModel):
    text: Text
    document: Annotated[str, StringConstraints(strip_whitespace=True)]


class _Findings(BaseModel):
    claims: list[_Claim]


class _Answer(BaseModel):
    yes: Chance
    no: Chance


class _Verdict(BaseModel):
    reason: Text
    eps_beat: _Answer | None = None
    beats_index: _Answer | None = None
    closes_above: _Answer | None = None


@dataclass(frozen=True)
class Findings:
    claims: tuple[Claim, ...]
    dropped: int


@dataclass(frozen=True)
class Answer:
    yes: Decimal
    no: Decimal


@dataclass(frozen=True)
class Verdict:
    reason: str
    answers: dict[Question, Answer]


def read_findings(text: str, role: Role, documents: Collection[str]) -> Findings:
    claims = _parse(_Findings, text).claims
    kept = tuple(Claim(c.text, c.document, role) for c in claims if c.document in documents)
    return Findings(kept, dropped=len(claims) - len(kept))


def read_verdict(text: str, questions: Sequence[Question]) -> Verdict:
    verdict = _parse(_Verdict, text)
    answers = {}
    for question in questions:
        answer: _Answer | None = getattr(verdict, question)
        if answer is None:
            raise BadAnswer
        answers[question] = Answer(_decimal(answer.yes), _decimal(answer.no))
    return Verdict(verdict.reason, answers)


def _parse[T: BaseModel](kind: type[T], text: str) -> T:
    block = CODE_BLOCK.fullmatch(text)
    try:
        return kind.model_validate_json(block[1] if block else text)
    except ValidationError:
        # Without its details, which would repeat the answer.
        raise BadAnswer from None


def _decimal(value: float) -> Decimal:
    return Decimal(repr(value)).quantize(FOUR_PLACES)
