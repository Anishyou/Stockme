"""What a question about the share price would be, worked out before anything is stored.

The preview and the asking both come here, so they cannot differ in anything but the time.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.db import TOO_LATE_TO_ASK, UNIQUE_VIOLATION, error_code
from stockme.models import Company, Country, Horizon, LevelKind, PriceQuestion
from stockme.questions.calendar import EXCHANGES
from stockme.questions.closes import Closes, ClosingPrice
from stockme.questions.terms import CannotAsk, Refusal, is_fresh, set_terms, usual_day

# A level ten times as high is a slip of the hand, or prices from before a split.
FURTHEST_LEVEL = 10
PLACES = Decimal("0.0001")  # As a price is stored.
TOO_LATE = "The deadline of this question has passed, so it can no longer be forecast"


@dataclass(frozen=True)
class Wish:
    """Either a horizon or a day, and a level unless it is the last close."""

    horizon: Horizon | None
    day: date | None
    level: Decimal | None


async def work_out(
    session: AsyncSession, closes: Closes, company: Company, wish: Wish, now: datetime
) -> PriceQuestion:
    """The question with everything that it would say, not stored. Raises CannotAsk."""
    exchange = EXCHANGES[Country(company.country)]
    last = check_close(company, await closes.latest_close(session, company), now)
    last_close = last.close.quantize(PLACES)
    level = last_close if wish.level is None else wish.level.quantize(PLACES)
    kind = LevelKind.LAST_CLOSE if level == last_close else LevelKind.CHOSEN
    day = usual_day(exchange, last.day, wish.horizon) if wish.horizon else wish.day
    assert day is not None  # noqa: S101  (a wish names one of the two)
    terms = set_terms(exchange, day, now, last.day if kind is LevelKind.LAST_CLOSE else None)
    if not last_close / FURTHEST_LEVEL <= level <= last_close * FURTHEST_LEVEL:
        raise CannotAsk(
            Refusal.LEVEL_TOO_FAR,
            f"The level is more than {FURTHEST_LEVEL} times away from the last close, "
            f"{last_close} {last.currency} on {last.day}",
            last_close=last,
        )
    question = PriceQuestion(
        company_id=company.id,
        day=terms.day,
        level=level,
        level_kind=kind,
        last_close=last_close,
        last_close_day=last.day,
        currency=last.currency,
        horizon=terms.horizon,
        lock_before=terms.lock_before,
        closes_at=terms.closes_at,
    )
    await refuse_the_same(session, question)
    return question


async def store(session: AsyncSession, question: PriceQuestion) -> None:
    """Whoever calls it has to commit."""
    session.add(question)
    try:
        await session.flush()
    except DBAPIError as error:
        await session.rollback()
        if error_code(error) == TOO_LATE_TO_ASK:
            raise CannotAsk(Refusal.DEADLINE_PASSED, TOO_LATE) from error
        if error_code(error) == UNIQUE_VIOLATION:  # Somebody asked it at the same moment.
            await refuse_the_same(session, question)
        raise


async def refuse_the_same(session: AsyncSession, question: PriceQuestion) -> None:
    same = await session.scalar(
        select(PriceQuestion.id).filter_by(
            company_id=question.company_id, day=question.day, level=question.level
        )
    )
    if same is not None:
        raise CannotAsk(
            Refusal.ASKED_ALREADY,
            f"This question has been asked already. It is number {same}",
            question_id=same,
        )


def check_close(company: Company, last: ClosingPrice | None, now: datetime) -> ClosingPrice:
    """The last close that is known, if a question can start from it. Raises CannotAsk."""
    exchange = EXCHANGES[Country(company.country)]
    if last is None:
        raise CannotAsk(
            Refusal.NO_CLOSE,
            f"No closing price of {company.name} is known yet. Collect its data first",
        )
    if not is_fresh(exchange, last.day, now):
        raise CannotAsk(
            Refusal.CLOSE_TOO_OLD,
            f"The last known close of {company.name} is from {last.day}, which is too old to ask "
            "who goes up from here. Collect its data first",
            last_close=last,
        )
    if last.currency != exchange.currency:
        raise CannotAsk(
            Refusal.OTHER_CURRENCY,
            f"The last close is in {last.currency}, not in {exchange.currency}",
            last_close=last,
        )
    return last
