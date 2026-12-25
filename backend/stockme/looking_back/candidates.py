"""Which forecasts can be looked back on, and until when something about them is published."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from stockme.lab.counting import LeftOut, Scored, judge_forecasts
from stockme.lab.records import LockedForecast, load_all
from stockme.models import (
    EarningsEvent,
    PriceQuestion,
    PriceResult,
    Question,
    Result,
)
from stockme.sources.after_result import NewsTime, news_after_close, news_after_report

type AnyResult = Result | PriceResult


@dataclass(frozen=True, slots=True)
class Candidate:
    """A forecast, what became of it, and the newest result if there is one."""

    question: Question
    forecast: LockedForecast
    judged: Scored | LeftOut
    result: AnyResult | None


async def find_candidates(
    session: AsyncSession, subjects: Collection[int]
) -> dict[int, list[Candidate]]:
    """All forecasts about these reports and price questions, by subject and in the order in which
    they were locked. The session has to look at one moment."""
    records = await load_all(session, subjects)
    results = await newest_results(session, subjects)
    found: dict[int, list[Candidate]] = {subject: [] for subject in subjects}
    for question, own in records.items():
        for forecast, judged in judge_forecasts(own):
            result = results.get((forecast.event_id, question))
            found[forecast.event_id].append(Candidate(question, forecast, judged, result))
    return found


async def newest_results(
    session: AsyncSession, subjects: Collection[int]
) -> Mapping[tuple[int, Question], AnyResult]:
    reported = await session.scalars(
        select(Result)
        .where(Result.event_id.in_(subjects))
        .ext(distinct_on(Result.event_id, Result.question))
        .order_by(Result.event_id, Result.question, Result.number.desc())
    )
    closed = await session.scalars(
        select(PriceResult)
        .where(PriceResult.question_id.in_(subjects))
        .ext(distinct_on(PriceResult.question_id))
        .order_by(PriceResult.question_id, PriceResult.number.desc())
    )
    newest: dict[tuple[int, Question], AnyResult] = {}
    newest.update({(r.event_id, Question(r.question)): r for r in reported})
    newest.update({(r.question_id, Question.CLOSES_ABOVE): r for r in closed})
    return newest


async def news_time(session: AsyncSession, subject: int, question: Question) -> NewsTime:
    """When the news about the result of one question are complete."""
    if question is Question.CLOSES_ABOVE:
        asked = await session.get_one(
            PriceQuestion, subject, options=[joinedload(PriceQuestion.company)]
        )
        return news_after_close(asked, asked.company)
    event = await session.get_one(
        EarningsEvent, subject, options=[joinedload(EarningsEvent.company)]
    )
    return news_after_report(event, event.company, question)
