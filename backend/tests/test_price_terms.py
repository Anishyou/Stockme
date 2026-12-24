"""Which day and horizon a question gets, by when it locks, and how splits are told apart."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import islice

import pytest

from stockme.models import Country, Horizon
from stockme.questions.calendar import EXCHANGES, LAST_DAY, ONE_DAY, Exchange, OutsideCalendar
from stockme.questions.closes import DIVIDENDS, SPLITS, jumped, shares_since
from stockme.questions.terms import SPANS, CannotAsk, is_fresh, set_terms, usual_day
from tests.price_helpers import Price

NEW_YORK, XETRA = EXCHANGES[Country.US], EXCHANGES[Country.DE]
THURSDAY = date(2026, 12, 24)
NOON = datetime(2026, 12, 24, 17, tzinfo=UTC)  # In New York.


def test_holidays_differ_between_the_exchanges() -> None:
    assert NEW_YORK.trades_on(THURSDAY)
    assert not XETRA.trades_on(THURSDAY)
    assert not NEW_YORK.trades_on(date(2026, 12, 25))
    assert not XETRA.trades_on(date(2026, 12, 26))  # A Saturday.
    assert XETRA.trades_on(date(2026, 11, 26))  # Thanksgiving is American.


@pytest.mark.parametrize("exchange", EXCHANGES.values(), ids=lambda e: e.currency)
@pytest.mark.parametrize("year", [2026, 2027, 2028])
def test_a_year_has_a_plausible_number_of_trading_days(exchange: object, year: int) -> None:
    assert exchange in (NEW_YORK, XETRA)
    chosen = NEW_YORK if exchange is NEW_YORK else XETRA
    assert 249 <= len(chosen.sessions(date(year, 1, 1), date(year, 12, 31))) <= 256
    assert all(day.weekday() < 5 for day in chosen.holidays)


def test_opening_and_closing_follow_the_clock_of_the_exchange() -> None:
    assert NEW_YORK.closing(date(2026, 7, 1)) == datetime(2026, 7, 1, 20, tzinfo=UTC)
    assert NEW_YORK.closing(date(2026, 12, 1)) == datetime(2026, 12, 1, 21, tzinfo=UTC)
    assert XETRA.opening(date(2026, 7, 1)) == datetime(2026, 7, 1, 7, tzinfo=UTC)


def test_after_the_calendar_nobody_guesses() -> None:
    with pytest.raises(OutsideCalendar):
        NEW_YORK.trades_on(LAST_DAY + timedelta(days=1))
    with pytest.raises(CannotAsk, match="only known"):
        usual_day(NEW_YORK, date(2028, 12, 20), Horizon.QUARTER)
    with pytest.raises(CannotAsk, match="only known"):
        set_terms(NEW_YORK, date(2029, 1, 10), datetime(2028, 12, 20, tzinfo=UTC))
    with pytest.raises(CannotAsk, match="only known"):
        is_fresh(NEW_YORK, date(2028, 12, 29), datetime(2029, 1, 2, tzinfo=UTC))


@pytest.mark.parametrize(
    ("horizon", "day"),
    [
        (Horizon.WEEK, date(2026, 12, 31)),
        (Horizon.MONTH, date(2027, 1, 26)),
        (Horizon.QUARTER, date(2027, 3, 29)),
    ],
)
def test_the_usual_days(horizon: Horizon, day: date) -> None:
    """Counted in sessions after Wednesday's close, so over Christmas and New Year."""
    assert usual_day(NEW_YORK, date(2026, 12, 23), horizon) == day
    terms = set_terms(NEW_YORK, day, NOON)
    assert terms.horizon is horizon
    left = [s for s in NEW_YORK.sessions(THURSDAY, day) if NEW_YORK.opening(s) >= terms.lock_before]
    assert len(left) == SPANS[horizon].least
    assert terms.closes_at == NEW_YORK.closing(day)


@pytest.mark.parametrize(
    ("horizon", "ended"), [(Horizon.WEEK, 2), (Horizon.MONTH, 2), (Horizon.QUARTER, 2)]
)
def test_goes_up_from_here_has_to_lock_before_a_third_session(horizon: Horizon, ended: int) -> None:
    last = date(2026, 12, 23)
    day = usual_day(NEW_YORK, last, horizon)
    terms = set_terms(NEW_YORK, day, NOON, from_close_of=last)
    assert terms.lock_before == NEW_YORK.opening(date(2026, 12, 29))  # After 24 and 28 December.
    just_before = terms.lock_before - timedelta(seconds=1)
    assert NEW_YORK.bells_since(last, just_before) == 2 * ended
    # Never later than for any other level, and nothing else depends on it.
    chosen = set_terms(NEW_YORK, day, NOON)
    assert chosen.lock_before >= terms.lock_before
    assert replace(chosen, lock_before=terms.lock_before) == terms


def test_a_near_day_keeps_its_earlier_deadline() -> None:
    last, day = date(2026, 12, 23), date(2026, 12, 29)
    assert set_terms(NEW_YORK, day, NOON - ONE_DAY, last) == set_terms(
        NEW_YORK, day, NOON - ONE_DAY
    )


@pytest.mark.parametrize("exchange", EXCHANGES.values(), ids=lambda e: e.currency)
def test_whoever_may_ask_can_still_lock(exchange: Exchange) -> None:
    """At every hour of half a year, with every close that is fresh enough."""
    for hour in range(24 * 180):
        now = datetime(2026, 11, 20, tzinfo=UTC) + timedelta(hours=hour)
        for last in islice(exchange.ended_sessions(now), 3):
            if is_fresh(exchange, last, now):
                day = usual_day(exchange, last, Horizon.MONTH)
                assert now < set_terms(exchange, day, now, last).lock_before


def test_bells_tell_what_a_moment_could_know() -> None:
    day = date(2026, 12, 23)
    moments = [
        (datetime(2026, 12, 23, 21, tzinfo=UTC), 0),  # It has just closed.
        (datetime(2026, 12, 24, 14, 29, tzinfo=UTC), 0),
        (datetime(2026, 12, 24, 14, 30, tzinfo=UTC), 1),
        (datetime(2026, 12, 24, 20, 59, tzinfo=UTC), 1),
        (datetime(2026, 12, 24, 21, tzinfo=UTC), 2),
        (datetime(2026, 12, 28, 14, 29, tzinfo=UTC), 2),  # Christmas and a weekend later.
        (datetime(2026, 12, 28, 14, 30, tzinfo=UTC), 3),
    ]
    assert [NEW_YORK.bells_since(day, now) for now, _ in moments] == [n for _, n in moments]


def test_a_weekly_question_for_friday_locks_before_wednesday_opens() -> None:
    terms = set_terms(NEW_YORK, date(2027, 1, 15), datetime(2027, 1, 8, 22, tzinfo=UTC))
    assert terms.lock_before == datetime(2027, 1, 13, 14, 30, tzinfo=UTC)


def test_every_day_has_one_horizon_and_time_left_to_lock() -> None:
    before = SPANS[Horizon.WEEK].least
    for day in NEW_YORK.sessions(THURSDAY, date(2027, 6, 1)):
        ahead = sum(NEW_YORK.opening(s) > NOON for s in NEW_YORK.sessions(THURSDAY, day))
        if before <= ahead <= SPANS[Horizon.QUARTER].most:
            terms = set_terms(NEW_YORK, day, NOON)
            span = SPANS[terms.horizon]
            assert span.least <= ahead <= span.most
            assert NOON < terms.lock_before < terms.closes_at
        else:
            with pytest.raises(CannotAsk, match="It has to be 3 to 70"):
                set_terms(NEW_YORK, day, NOON)


@pytest.mark.parametrize(
    "day", [date(2026, 12, 23), date(2026, 12, 25), date(2027, 1, 2), date(2020, 1, 2)]
)
def test_days_without_trading_and_past_ones_are_refused(day: date) -> None:
    with pytest.raises(CannotAsk):
        set_terms(NEW_YORK, day, NOON)


def test_an_old_close_no_longer_says_where_the_share_stands() -> None:
    assert is_fresh(NEW_YORK, date(2026, 12, 23), NOON)
    assert is_fresh(NEW_YORK, date(2026, 12, 22), NOON)
    assert not is_fresh(NEW_YORK, date(2026, 12, 21), NOON)
    assert not is_fresh(NEW_YORK, THURSDAY, NOON)  # It has not closed yet.


@pytest.mark.parametrize(
    ("before", "after", "shares"),
    [
        (("100", "100"), ("120", "120"), "1"),
        # A quarter's dividend, and a whole year's as German companies pay it.
        (("100", "99.2"), ("101", "101"), "1"),
        (("100", "92"), ("95", "95"), "1"),
        (("500", "250"), ("260", "260"), "2"),
        (("500", "49.5"), ("52", "52"), "10"),
        (("300", "200"), ("201", "201"), "1.5"),
        (("2", "20"), ("21", "21"), "0.1"),  # One for ten.
        # Both days changed by a later dividend.
        (("500", "245"), ("260", "254.8"), "2"),
        # Neither a usual split nor dividends, so nobody guesses.
        (("100", "80"), ("85", "85"), None),
        (("100", "8.5"), ("9", "9"), None),
        # The first day is too old to be renewed, so it has missed dividends of the later one.
        (("100", "100"), ("101", "87.9"), "1"),
        (("100", "100"), ("101", "85.8"), None),
    ],
)
def test_how_many_shares_one_share_became(
    before: tuple[str, str], after: tuple[str, str], shares: str | None
) -> None:
    first, second = (
        Price(day, Decimal(close), Decimal(adjusted))
        for day, (close, adjusted) in ((THURSDAY, before), (date(2027, 1, 4), after))
    )
    assert not [split for split in SPLITS if 1 / DIVIDENDS <= split <= DIVIDENDS]
    assert shares_since(first, second) == (None if shares is None else Decimal(shares))


@pytest.mark.parametrize(
    ("after", "suspicious"),
    [("134.9", False), ("135", True), ("74.1", False), ("74.07", True), ("66.7", True)],
)
def test_a_move_that_could_be_an_unknown_split(after: str, suspicious: bool) -> None:
    """The smallest usual one is three for two, on top of an ordinary day."""
    first = Price(THURSDAY, Decimal(100), Decimal(100))
    second = Price(date(2026, 12, 28), Decimal(after), Decimal(after))
    assert jumped(first, second) is suspicious
