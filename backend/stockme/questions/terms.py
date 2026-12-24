"""Which day a question is about, how far ahead that is, and when a forecast has to lock.

The reasons are in docs/specs/022-price-questions.md. Changing a number here once forecasts
are locked would mix questions of different difficulty in one score.
"""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from itertools import islice

from stockme.models import Horizon
from stockme.questions.calendar import Exchange, OutsideCalendar
from stockme.questions.closes import ClosingPrice


@dataclass(frozen=True)
class Span:
    """In sessions. `least` and `most` are how many still have to open when the forecast locks."""

    least: int
    usual: int  # After the day of the last close.
    most: int


# Without a gap, so that every day from the third session on belongs to one horizon.
SPANS = {
    Horizon.WEEK: Span(3, 5, 9),
    Horizon.MONTH: Span(10, 21, 30),
    Horizon.QUARTER: Span(31, 63, 70),
}
NEAREST = min(span.least for span in SPANS.values())
FURTHEST = max(span.most for span in SPANS.values())
# The last close may be from one session before the newest one: sources need some hours.
FRESH_SESSIONS = 2
# How many sessions may have ended after the last close when a forecast locks, if that close
# is the level. With each of them "goes up from here" turns more into "stays above".
SESSIONS_TO_LOCK = 2


class Refusal(StrEnum):
    """Why something cannot be asked: a fixed word for programs, beside a sentence for people."""

    NO_COMPANY = "no_company"
    NO_SOURCE = "no_source"  # Nothing collects daily prices.
    NO_CLOSE = "no_close"
    CLOSE_TOO_OLD = "close_too_old"
    OTHER_CURRENCY = "other_currency"
    OUTSIDE_CALENDAR = "outside_calendar"  # Nobody has written down the holidays.
    NO_TRADING_DAY = "no_trading_day"  # Or one that has passed.
    TOO_NEAR = "too_near"
    TOO_FAR = "too_far"
    LEVEL_TOO_FAR = "level_too_far"
    ASKED_ALREADY = "asked_already"
    TERMS_CHANGED = "terms_changed"  # Since the preview.
    DEADLINE_PASSED = "deadline_passed"  # Between working out the terms and storing them.


class CannotAsk(Exception):
    """The message is shown. The rest is for programs, as far as it applies."""

    def __init__(
        self,
        refusal: Refusal,
        message: str,
        *,
        question_id: int | None = None,
        last_close: ClosingPrice | None = None,
    ) -> None:
        super().__init__(message)
        self.refusal = refusal
        self.question_id = question_id
        self.last_close = last_close


@dataclass(frozen=True)
class Terms:
    day: date
    horizon: Horizon
    lock_before: datetime
    closes_at: datetime


def usual_day(exchange: Exchange, last_close_day: date, horizon: Horizon) -> date:
    count = SPANS[horizon].usual
    try:
        *_, day = islice(exchange.sessions_after(last_close_day), count)
    except OutsideCalendar as problem:
        raise CannotAsk(Refusal.OUTSIDE_CALENDAR, str(problem)) from None
    return day


def set_terms(
    exchange: Exchange, day: date, now: datetime, from_close_of: date | None = None
) -> Terms:
    """Raises CannotAsk for a day that nobody can fairly forecast from now on.

    `from_close_of` is the day of the last close if that is the level, or None for a level that
    somebody chose. It has to be fresh, or the deadline may have passed already.
    """
    today = exchange.today(now)
    try:
        if day < today or not exchange.trades_on(day):
            raise CannotAsk(
                Refusal.NO_TRADING_DAY, f"{day} is not a coming trading day in {exchange.name}"
            )
        ahead = [s for s in exchange.sessions(today, day) if exchange.opening(s) > now]
    except OutsideCalendar as problem:
        raise CannotAsk(Refusal.OUTSIDE_CALENDAR, str(problem)) from None
    if not NEAREST <= len(ahead) <= FURTHEST:
        raise CannotAsk(
            Refusal.TOO_NEAR if len(ahead) < NEAREST else Refusal.TOO_FAR,
            f"Between now and the close on {day}, {len(ahead)} trading days begin. "
            f"It has to be {NEAREST} to {FURTHEST}",
        )
    horizon = next(h for h, span in SPANS.items() if len(ahead) <= span.most)
    lock_before = exchange.opening(ahead[-SPANS[horizon].least])
    if from_close_of is not None:
        # The opening of the next session and not its close: once it trades, everybody sees
        # the price of a third day.
        *_, too_late = islice(exchange.sessions_after(from_close_of), SESSIONS_TO_LOCK + 1)
        lock_before = min(lock_before, exchange.opening(too_late))
    return Terms(
        day=day,
        horizon=horizon,
        lock_before=lock_before,
        closes_at=exchange.closing(day),
    )


def oldest_fresh(exchange: Exchange, now: datetime) -> date:
    """The first day whose close may still be the last one. Raises CannotAsk."""
    try:
        *_, oldest = islice(exchange.ended_sessions(now), FRESH_SESSIONS)
    except OutsideCalendar as problem:
        raise CannotAsk(Refusal.OUTSIDE_CALENDAR, str(problem)) from None
    return oldest


def is_fresh(exchange: Exchange, last_close_day: date, now: datetime) -> bool:
    """Whether "above the last close" still means "goes up from here"."""
    return oldest_fresh(exchange, now) <= last_close_day and exchange.closing(last_close_day) <= now
