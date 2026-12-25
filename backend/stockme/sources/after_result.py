"""News after a result, for whoever looks back on a forecast.

They go on until the end of the day after the result. A source without a daily limit is asked every
day anyway. One with a limit gives the company one turn once that day is over.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.models import (
    Company,
    Country,
    EarningsEvent,
    Forecast,
    PriceQuestion,
    PriceResult,
    Question,
    Result,
)
from stockme.questions.calendar import EXCHANGES, ONE_DAY, Exchange, OutsideCalendar
from stockme.sources.collector import AFTER_THE_RESULT
from stockme.sources.documents import end_of_day


@dataclass(frozen=True)
class NewsTime:
    """When the news about one result are complete, and how long anybody waits for them."""

    company_id: int
    country: Country
    end: datetime  # Of the day after the result.
    last_call: datetime  # After this, nobody is asked for them any more.

    @property
    def first_day(self) -> date:
        """The first whole day (UTC) after the end. Collections are only known by their day."""
        end = self.end.astimezone(UTC)
        return end.date() if end.time() == time() else end.date() + ONE_DAY


def news_after_report(event: EarningsEvent, company: Company, question: Question) -> NewsTime:
    exchange = EXCHANGES[Country(company.country)]
    day = exchange.today(event.report_at)
    if question is Question.BEATS_INDEX:
        day = _first_session(exchange, event.report_at) or day
    return _news_time(company, day, event.report_at)


def news_after_close(asked: PriceQuestion, company: Company) -> NewsTime:
    return _news_time(company, asked.day, asked.closes_at)


async def whose_news_are_due(session: AsyncSession) -> dict[int, date]:
    """The companies with a forecast that has got its result and whose news are complete now. The
    day is the first one on which a collection brings all of them."""
    now = (await session.scalars(select(func.clock_timestamp()))).one()
    due: dict[int, date] = {}
    for news in [*await _reported(session, now), *await _closed(session, now)]:
        if news.first_day <= now.astimezone(UTC).date():
            due[news.company_id] = max(news.first_day, due.get(news.company_id, news.first_day))
    return due


async def _reported(session: AsyncSession, now: datetime) -> list[NewsTime]:
    rows = await session.execute(
        select(EarningsEvent, Company, Result.question)
        .join(Company, Company.id == EarningsEvent.company_id)
        .join(Result, Result.event_id == EarningsEvent.id)
        .where(
            EarningsEvent.report_at > now - AFTER_THE_RESULT,
            exists().where(
                Forecast.event_id == EarningsEvent.id, Forecast.question == Result.question
            ),
        )
    )
    return [news_after_report(event, company, Question(asked)) for event, company, asked in rows]


async def _closed(session: AsyncSession, now: datetime) -> list[NewsTime]:
    rows = await session.execute(
        select(PriceQuestion, Company)
        .join(Company, Company.id == PriceQuestion.company_id)
        .join(PriceResult, PriceResult.question_id == PriceQuestion.id)
        .where(
            PriceQuestion.closes_at > now - AFTER_THE_RESULT,
            exists().where(Forecast.event_id == PriceQuestion.id),
        )
    )
    return [news_after_close(asked, company) for asked, company in rows]


def _news_time(company: Company, day: date, happened_at: datetime) -> NewsTime:
    country = Country(company.country)
    end = end_of_day(day + ONE_DAY, EXCHANGES[country].zone.key)
    return NewsTime(company.id, country, end, happened_at + AFTER_THE_RESULT)


def _first_session(exchange: Exchange, report_at: datetime) -> date | None:
    """The one that could react to the report. Nothing beyond the calendar."""
    today = exchange.today(report_at)
    try:
        if exchange.trades_on(today) and report_at < exchange.closing(today):
            return today
        return next(exchange.sessions_after(today))
    except OutsideCalendar:
        return None
