"""Which forecasts can be looked back on, and until when something about them is published."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from stockme.lab.counting import LeftOut, Scored, judge_forecasts
from stockme.lab.records import LockedForecast, load_all
from stockme.models import (
    Country,
    EarningsEvent,
    PriceQuestion,
    PriceResult,
    Question,
    Result,
)
from stockme.questions.calendar import EXCHANGES, ONE_DAY, Exchange, OutsideCalendar
from stockme.sources.documents import end_of_day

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


async def company_and_end(
    session: AsyncSession, subject: int, question: Question
) -> tuple[int, datetime]:
    """The company, and the end of the day after the result."""
    about: EarningsEvent | PriceQuestion
    if question is Question.CLOSES_ABOVE:
        about = await session.get_one(
            PriceQuestion, subject, options=[joinedload(PriceQuestion.company)]
        )
        day, exchange = about.day, EXCHANGES[Country(about.company.country)]
    else:
        about = await session.get_one(
            EarningsEvent, subject, options=[joinedload(EarningsEvent.company)]
        )
        exchange = EXCHANGES[Country(about.company.country)]
        day = exchange.today(about.report_at)
        if question is Question.BEATS_INDEX:
            day = _first_session(exchange, about.report_at) or day
    return about.company_id, end_of_day(day + ONE_DAY, exchange.zone.key)


def _first_session(exchange: Exchange, report_at: datetime) -> date | None:
    """The one that could react to the report. Nothing beyond the calendar."""
    today = exchange.today(report_at)
    try:
        if exchange.trades_on(today) and report_at < exchange.closing(today):
            return today
        return next(exchange.sessions_after(today))
    except OutsideCalendar:
        return None
