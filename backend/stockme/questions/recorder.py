"""Records how each question turned out, by itself and without a model."""

import asyncio
import logging
import traceback
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from stockme.db import (
    NOTHING_TO_CORRECT,
    RESULT_EXISTS,
    UNIQUE_VIOLATION,
    SessionFactory,
    error_code,
    one_moment,
)
from stockme.models import Country, PriceQuestion, PriceResult
from stockme.questions.calendar import EXCHANGES
from stockme.questions.closes import Closes, shares_along

log = logging.getLogger(__name__)

CHECK_EVERY = 3600.0
TIME_TO_CLOSE = 2.0
# As the table stores them, so that the same facts are not taken for a correction.
CLOSE_PLACES = Decimal("0.0001")
SHARES_PLACES = Decimal("0.0000000001")


class Recorded(StrEnum):
    """What came of looking for a close."""

    NEW = "new"
    SAME = "same"  # As the newest result says already.
    NO_CLOSE = "no_close"
    SPLITS_UNKNOWN = "splits_unknown"  # The close is there, but it may count other shares.


@dataclass(frozen=True)
class Facts:
    close: Decimal
    shares: Decimal
    currency: str
    source: str


class Recorder:
    def __init__(self, sessions: SessionFactory, closes: Closes) -> None:
        self.check_every = CHECK_EVERY
        self._sessions = sessions
        self._closes = closes
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._work(), name="price results")

    async def close(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.wait([self._task], timeout=TIME_TO_CLOSE)

    async def _work(self) -> None:
        while True:
            try:
                await self.record_due()
            except Exception as fault:  # Such as a database that is away.
                _log_without_message("Looking for ended price questions", fault)
            await asyncio.sleep(self.check_every)

    async def record_due(self) -> int:
        """Answers every question whose day has ended, as far as its close is known."""
        answered = select(PriceResult.id).where(PriceResult.question_id == PriceQuestion.id)
        due = (
            select(PriceQuestion.id)
            .where(PriceQuestion.closes_at <= func.clock_timestamp(), ~answered.exists())
            .order_by(PriceQuestion.closes_at, PriceQuestion.id)
        )
        async with self._sessions() as session:
            waiting = (await session.scalars(due)).all()
        new = 0
        for question_id in waiting:
            try:
                new += await self.record(question_id) is Recorded.NEW
            except Exception as fault:  # One odd price must not hold up the others.
                _log_without_message(f"Recording the result of price question {question_id}", fault)
        return new

    async def record(self, question_id: int, reason: str | None = None) -> Recorded:
        """With a reason, a close that has changed since becomes a correction."""
        try:
            async with self._sessions.begin() as session:
                # Two closes from before and after a correction could make up a split.
                await one_moment(session)
                question = await session.get_one(
                    PriceQuestion, question_id, options=[joinedload(PriceQuestion.company)]
                )
                facts = await self._look_up(session, question)
                if isinstance(facts, Recorded):
                    return facts
                newest = await session.scalar(
                    select(PriceResult)
                    .where(PriceResult.question_id == question_id)
                    .order_by(PriceResult.number.desc())
                    .limit(1)
                )
                if newest and facts == Facts(
                    newest.close, newest.shares, newest.currency, newest.source
                ):
                    return Recorded.SAME
                session.add(
                    PriceResult(
                        question_id=question_id,
                        close=facts.close,
                        shares=facts.shares,
                        currency=facts.currency,
                        source=facts.source,
                        # The first result has none, whoever asked for it.
                        reason=reason if newest else None,
                    )
                )
        except DBAPIError as error:
            # Somebody else recorded it at the same moment.
            if error_code(error) in (RESULT_EXISTS, NOTHING_TO_CORRECT, UNIQUE_VIOLATION):
                return Recorded.SAME
            raise
        return Recorded.NEW

    async def _look_up(self, session: AsyncSession, question: PriceQuestion) -> Facts | Recorded:
        closing = await self._closes.close_on(session, question.company, question.day)
        if closing is None:
            return Recorded.NO_CLOSE
        if closing.day != question.day:
            raise ValueError("The close is from another day than the one asked about")
        first, last = question.last_close_day, question.day
        found = await self._closes.closes_between(session, [question.company_id], first, last)
        closes = found.get(question.company_id, {})
        latest = await self._closes.latest_close(session, question.company)
        if first not in closes or latest is None:
            return Recorded.SPLITS_UNKNOWN
        exchange = EXCHANGES[Country(question.company.country)]
        shares = shares_along(exchange, [closes[day] for day in sorted(closes)], latest.day)
        if shares is None:
            return Recorded.SPLITS_UNKNOWN
        return Facts(
            closing.close.quantize(CLOSE_PLACES),
            shares.quantize(SHARES_PLACES),
            closing.currency,
            closing.source,
        )


def _log_without_message(what: str, fault: Exception) -> None:
    """Where it happened, but not the message: that can hold what a source wrote."""
    where = "".join(traceback.format_tb(fault.__traceback__))
    log.error("%s failed with %s\n%s", what, type(fault).__name__, where)
