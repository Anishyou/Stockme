"""When a forecast starts by itself. No database: only the calendar and the constants."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from stockme.by_itself.windows import WEEK, before_report, weeks
from stockme.models import Country
from stockme.questions.calendar import EXCHANGES
from stockme.sources.finnhub_earnings import report_time

BERLIN = ZoneInfo("Europe/Berlin")
NEW_YORK = ZoneInfo("America/New_York")


def berlin(*when: int) -> datetime:
    return datetime(*when, tzinfo=BERLIN)  # type: ignore[arg-type,misc]


# Each with the report time that the calendar source would give it.
@pytest.mark.parametrize(
    ("country", "day", "hour", "opens", "ends"),
    [
        # German, and US without an hour or before trading: 0:00 at home is the earliest guess.
        ("DE", (2027, 2, 24), None, (2027, 2, 23, 1), (2027, 2, 23, 22)),
        ("DE", (2027, 7, 28), "amc", (2027, 7, 27, 2), (2027, 7, 27, 22)),
        ("US", (2027, 1, 27), "bmo", (2027, 1, 26, 1), (2027, 1, 27, 4)),
        ("US", (2027, 1, 27), None, (2027, 1, 26, 1), (2027, 1, 27, 4)),
        ("US", (2027, 1, 27), "dmh", (2027, 1, 27, 1), (2027, 1, 27, 13, 30)),
        # After trading: it knows the news of the day before, and the day is there to start.
        ("US", (2027, 1, 27), "amc", (2027, 1, 27, 1), (2027, 1, 27, 20)),
        ("US", (2027, 7, 28), "amc", (2027, 7, 28, 2), (2027, 7, 28, 20)),
        # Monday morning: the window is on Sunday, for this counts every day.
        ("DE", (2027, 3, 1), None, (2027, 2, 28, 1), (2027, 2, 28, 22)),
        # The day after a holiday, and a day with half a session.
        ("DE", (2027, 1, 4), None, (2027, 1, 3, 1), (2027, 1, 3, 22)),
        ("US", (2026, 11, 27), "amc", (2026, 11, 27, 1), (2026, 11, 27, 17)),
    ],
)
def test_the_window_before_a_report(
    country: str,
    day: tuple[int, int, int],
    hour: str | None,
    opens: tuple[int, ...],
    ends: tuple[int, ...],
) -> None:
    report_at = report_time(Country(country), date(*day), hour)
    window = before_report(report_at)
    assert (window.opens, window.ends) == (berlin(*opens), berlin(*ends))
    assert window.news_of == window.opens.date()  # Collections count by the day in UTC.
    assert window.opens < window.waits_until < window.ends


def test_every_report_time_leaves_most_of_a_day() -> None:
    """Also one that the owner has typed in."""
    for minutes in range(0, 24 * 60, 7):
        report_at = datetime(2027, 3, 27, tzinfo=UTC) + timedelta(minutes=minutes)
        window = before_report(report_at)
        assert timedelta(hours=10) <= window.ends - window.opens < timedelta(hours=34)
        assert report_at - window.ends == timedelta(hours=2)


def of(country: Country, first: datetime, days: int = 7) -> list[tuple[date, datetime, datetime]]:
    return [
        (session, window.opens, window.ends)
        for session, window in weeks(EXCHANGES[country], first, first + timedelta(days=days))
    ]


def test_the_weekly_window_is_the_time_between_two_weeks() -> None:
    first = berlin(2027, 2, 10, 12)  # A Wednesday
    assert of(Country.DE, first) == [
        (date(2027, 2, 12), berlin(2027, 2, 12, 17, 35), berlin(2027, 2, 15, 7))
    ]
    # 15 February is a holiday in New York only.
    assert of(Country.US, first) == [
        (date(2027, 2, 12), berlin(2027, 2, 12, 22), berlin(2027, 2, 16, 13, 30))
    ]
    [(_, window)] = weeks(EXCHANGES[Country.DE], first, first + WEEK)
    assert window.news_of == date(2027, 2, 13)  # Which brings what was new on Friday.


def test_a_holiday_on_friday_or_monday_moves_the_weekly_window() -> None:
    """Easter 2027: closed from Good Friday, in Frankfurt until Monday."""
    first = berlin(2027, 3, 23)
    assert of(Country.DE, first, 6) == [
        (date(2027, 3, 25), berlin(2027, 3, 25, 17, 35), berlin(2027, 3, 30, 7))
    ]
    assert of(Country.US, first, 6) == [
        (
            date(2027, 3, 25),
            datetime(2027, 3, 25, 16, tzinfo=NEW_YORK),
            datetime(2027, 3, 29, 7, 30, tzinfo=NEW_YORK),
        )
    ]


def test_an_open_window_is_there_until_it_ends_and_none_is_beyond_the_calendar() -> None:
    monday = berlin(2027, 2, 15, 6, 59)
    assert [day for day, *_ in of(Country.DE, monday)] == [date(2027, 2, 12), date(2027, 2, 19)]
    assert [day for day, *_ in of(Country.DE, monday + timedelta(minutes=1))] == [date(2027, 2, 19)]
    end = berlin(2028, 12, 20)
    assert [day for day, *_ in of(Country.DE, end, 60)] == [date(2028, 12, 22)]
    assert of(Country.DE, berlin(2030, 1, 1)) == []


def test_every_week_has_one_window_and_the_exchange_is_closed_in_it() -> None:
    for exchange in EXCHANGES.values():
        found = list(weeks(exchange, berlin(2026, 2, 1), berlin(2028, 11, 30)))
        assert len({session.isocalendar()[:2] for session, _ in found}) == len(found) == 148
        for _, window in found:
            assert not exchange.is_open(window.opens)
            assert not exchange.is_open(window.ends)
            assert exchange.bells_since(window.opens.date(), window.ends) == 0
