"""News after a result, for whoever looks back on a forecast.

They go on until the end of the day after the result. A source without a daily limit is asked every
day anyway. One with a limit can give the company a turn once that day is over.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.models import (
    Company,
    Country,
    EarningsEvent,
    Forecast,
    PriceQuestion,
    Question,
)
from stockme.questions.calendar import EXCHANGES, ONE_DAY, Exchange, OutsideCalendar
from stockme.sources.documents import end_of_day

STILL_COLLECTED = timedelta(days=6)  # Counted from the end of the day after the result.
# From a report until then, with a long weekend before the first session. Only to read less.
LONGEST = timedelta(days=30)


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
    return _news_time(company, day)


def news_after_close(asked: PriceQuestion, company: Company) -> NewsTime:
    return _news_time(company, asked.day)


async def still_wanted(session: AsyncSession) -> set[int]:
    """The companies whose news are collected although a report or close is over, for whoever
    looks back on a forecast about it."""
    now = (await session.scalars(select(func.clock_timestamp()))).one()
    reports = await session.execute(
        select(EarningsEvent, Company, Forecast.question)
        .join(Company, Company.id == EarningsEvent.company_id)
        .join(Forecast, Forecast.event_id == EarningsEvent.id)
        .where(EarningsEvent.report_at.between(now - LONGEST, now))
    )
    closes = await session.execute(
        select(PriceQuestion, Company)
        .join(Company, Company.id == PriceQuestion.company_id)
        .where(
            PriceQuestion.closes_at.between(now - LONGEST, now),
            exists().where(Forecast.event_id == PriceQuestion.id),
        )
    )
    times = [
        *(news_after_report(event, company, Question(asked)) for event, company, asked in reports),
        *(news_after_close(asked, company) for asked, company in closes),
    ]
    return {news.company_id for news in times if now < news.last_call}


def _news_time(company: Company, day: date) -> NewsTime:
    country = Country(company.country)
    end = end_of_day(day + ONE_DAY, EXCHANGES[country].zone.key)
    return NewsTime(company.id, country, end, end + STILL_COLLECTED)


def _first_session(exchange: Exchange, report_at: datetime) -> date | None:
    """The one that could react to the report. Nothing beyond the calendar."""
    today = exchange.today(report_at)
    try:
        if exchange.trades_on(today) and report_at < exchange.closing(today):
            return today
        return next(exchange.sessions_after(today))
    except OutsideCalendar:
        return None
