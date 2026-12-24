"""Which day and horizon a question gets, by when it locks, and how splits are told apart."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from stockme.models import Country, Horizon
from stockme.questions.calendar import EXCHANGES, LAST_DAY, OutsideCalendar
from stockme.questions.closes import shares_since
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
    ],
)
def test_how_many_shares_one_share_became(
    before: tuple[str, str], after: tuple[str, str], shares: str | None
) -> None:
    first, second = (
        Price(day, Decimal(close), Decimal(adjusted))
        for day, (close, adjusted) in ((THURSDAY, before), (date(2027, 1, 4), after))
    )
    assert shares_since(first, second) == (None if shares is None else Decimal(shares))
