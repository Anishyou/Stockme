"""Whether a run would count, said before it starts. Only the first forecast that a version
locks for a report or price question is scored, see lab/counting.py."""

from collections.abc import Sequence, Set
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import ARRAY, Text, func, literal, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.chat.phrases import about
from stockme.forecasting.price_prompts import PRICE_PROMPT_VERSION
from stockme.forecasting.prompts import PROMPT_VERSION
from stockme.models import (
    EarningsEvent,
    Forecast,
    LineupAgent,
    PriceQuestion,
    Question,
    Role,
    Run,
    RunStatus,
)

ABOUT = {
    Question.EPS_BEAT: "whether the EPS beats the estimate",
    Question.BEATS_INDEX: "whether the share beats the index",
}


class CountingWord(StrEnum):
    FIRST = "first"
    PARTLY = "partly"
    RUNNING = "running"
    ALREADY_LOCKED = "already_locked"


@dataclass(frozen=True)
class Counting:
    word: CountingWord
    text: str
    needs_confirmation: bool  # It costs money and would not be scored, as far as we know.


async def find_lineup(session: AsyncSession, agents: Sequence[tuple[Role, str]]) -> int | None:
    """The newest one with exactly these agents in this order."""
    a = LineupAgent
    names = func.array_agg(aggregate_order_by(a.role + " " + a.model, a.position))
    same = literal([f"{role} {model}" for role, model in agents], ARRAY(Text))
    found: int | None = await session.scalar(
        select(a.lineup_id)
        .group_by(a.lineup_id)
        .having(names == same)
        .order_by(a.lineup_id.desc())
        .limit(1)
    )
    return found


async def foresee_counting(
    session: AsyncSession,
    subject: EarningsEvent | PriceQuestion,
    lineup_id: int | None,  # None: never saved, so it has no runs.
    *,
    free: bool,
    usual_usd: Decimal | None,
) -> Counting | None:
    """What a run would be now. None if there is nothing to say about it.

    It only looks. For a start, the turn of the paid starts has to be taken before, so that no
    other run begins in between.
    """
    asked = _questions(subject)
    locked, open_ = await _taken(session, subject, lineup_id) if lineup_id else (set(), set())
    noun = "question" if isinstance(subject, PriceQuestion) else "report"
    cost = "" if free or not usual_usd else f", and it usually costs {about(usual_usd)}"
    if asked <= locked:
        return Counting(
            CountingWord.ALREADY_LOCKED,
            f"This lineup has already locked a forecast for this {noun}. Only the first one "
            f"counts, so another run will not be scored{cost}.",
            needs_confirmation=not free,
        )
    if asked <= locked | open_:
        return Counting(
            CountingWord.RUNNING,
            f"A run of this lineup for this {noun} is already on. Only the first forecast to "
            f"lock counts, so one of the two will not be scored{cost}.",
            needs_confirmation=not free,
        )
    if done := asked & locked:
        left = asked - locked
        return Counting(
            CountingWord.PARTLY,
            f"This lineup has already locked a forecast about {_named(done)}. Only the first one "
            f"counts, so of this run only the forecast about {_named(left)} will be scored.",
            needs_confirmation=False,
        )
    if free:
        return None
    return Counting(
        CountingWord.FIRST,
        f"This is the run that counts: only the first forecast that this lineup locks for this "
        f"{noun} is scored.",
        needs_confirmation=False,
    )


def _questions(subject: EarningsEvent | PriceQuestion) -> set[Question]:
    if isinstance(subject, PriceQuestion):
        return {Question.CLOSES_ABOVE}
    return _about_a_report(subject.eps_estimate)


def _about_a_report(eps_estimate: Decimal | None) -> set[Question]:
    """As in Case.questions."""
    return {Question.BEATS_INDEX} | ({Question.EPS_BEAT} if eps_estimate is not None else set())


async def _taken(
    session: AsyncSession, subject: EarningsEvent | PriceQuestion, lineup_id: int
) -> tuple[set[Question], set[Question]]:
    """The questions that this version has locked, and those that its open runs ask."""
    is_price = isinstance(subject, PriceQuestion)
    prompts = PRICE_PROMPT_VERSION if is_price else PROMPT_VERSION
    same = (Run.event_id == subject.id, Run.lineup_id == lineup_id, Run.prompt_version == prompts)
    # The open ones first: a run that locks in between is then in both and not in neither.
    estimates = await session.scalars(
        select(Run.eps_estimate).where(*same, Run.status == RunStatus.RUNNING)
    )
    open_: set[Question] = set()
    for estimate in estimates:
        open_ |= {Question.CLOSES_ABOVE} if is_price else _about_a_report(estimate)
    locked = await session.scalars(
        select(Forecast.question).join(Run, Run.id == Forecast.run_id).where(*same).distinct()
    )
    return {Question(question) for question in locked}, open_


def _named(questions: Set[Question]) -> str:
    return " and ".join(ABOUT[question] for question in Question if question in questions)
