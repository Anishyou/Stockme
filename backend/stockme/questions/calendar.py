"""On which days the two home exchanges trade, and when.

The holidays were compared by code on 24 December 2026, but neither original page was opened:
- New York: all three years equal the calendar of the NYSE of 23 December 2025, as quoted by a
  web search. The page itself, "NYSE Group Announces 2026, 2027 and 2028 Holiday and Early
  Closings Calendar" at ir.theice.com, was blocked.
- Xetra: equal to the rule quoted from the calendar of STOXX (1 January, Good Friday, Easter
  Monday, 1 May, 24, 25, 26 and 31 December, without weekends), with Easter worked out
  independently. Deutsche Boerse itself was only quoted for the end of 2026, and says that
  future years may change.

Independently, a reviewer compared both with the package exchange_calendars 4.13.4 (XNYS and
XETR): every trading day of 2026 to 2028 is the same.

A wrong day cannot make a wrong score, see docs/specs/022-price-questions.md. To go beyond
2028, add the holidays and move LAST_DAY.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from stockme.models import Country

FIRST_DAY = date(2026, 1, 1)
LAST_DAY = date(2028, 12, 31)
ONE_DAY = timedelta(days=1)
SATURDAY = 5

# Without days on which only the last hours are cut off, such as 24 December: they count.
NEW_YORK_HOLIDAYS = frozenset(
    {
        date(2026, 1, 1),  # New Year
        date(2026, 1, 19),  # Martin Luther King Day
        date(2026, 2, 16),  # Presidents' Day
        date(2026, 4, 3),  # Good Friday
        date(2026, 5, 25),  # Memorial Day
        date(2026, 6, 19),  # Juneteenth
        date(2026, 7, 3),  # Independence Day, which is a Saturday
        date(2026, 9, 7),  # Labor Day
        date(2026, 11, 26),  # Thanksgiving
        date(2026, 12, 25),  # Christmas
        date(2027, 1, 1),
        date(2027, 1, 18),
        date(2027, 2, 15),
        date(2027, 3, 26),
        date(2027, 5, 31),
        date(2027, 6, 18),  # Juneteenth, which is a Saturday
        date(2027, 7, 5),  # Independence Day, which is a Sunday
        date(2027, 9, 6),
        date(2027, 11, 25),
        date(2027, 12, 24),  # Christmas, which is a Saturday
        # New Year 2028 is a Saturday. It is the one holiday that is not made up for.
        date(2028, 1, 17),
        date(2028, 2, 21),
        date(2028, 4, 14),
        date(2028, 5, 29),
        date(2028, 6, 19),
        date(2028, 7, 4),
        date(2028, 9, 4),
        date(2028, 11, 23),
        date(2028, 12, 25),
    }
)

# Those on a weekend are left out. Whit Monday and 3 October are trading days.
XETRA_HOLIDAYS = frozenset(
    {
        date(2026, 1, 1),  # New Year
        date(2026, 4, 3),  # Good Friday
        date(2026, 4, 6),  # Easter Monday
        date(2026, 5, 1),  # Labour Day
        date(2026, 12, 24),  # Christmas Eve
        date(2026, 12, 25),  # Christmas
        date(2026, 12, 31),  # New Year's Eve
        date(2027, 1, 1),
        date(2027, 3, 26),
        date(2027, 3, 29),
        date(2027, 12, 24),
        date(2027, 12, 31),
        date(2028, 4, 14),
        date(2028, 4, 17),
        date(2028, 5, 1),
        date(2028, 12, 25),
        date(2028, 12, 26),  # Second day of Christmas
    }
)


class OutsideCalendar(Exception):
    """A day whose holidays nobody has written down."""


@dataclass(frozen=True)
class Exchange:
    name: str
    currency: str
    zone: ZoneInfo
    opens: time
    closes: time  # On an ordinary day, with the closing auction. Never later than that.
    holidays: frozenset[date]

    def trades_on(self, day: date) -> bool:
        if not FIRST_DAY <= day <= LAST_DAY:
            raise OutsideCalendar(
                f"The trading days are only known from {FIRST_DAY} to {LAST_DAY}, not for {day}"
            )
        return day.weekday() < SATURDAY and day not in self.holidays

    def opening(self, day: date) -> datetime:
        return datetime.combine(day, self.opens, self.zone).astimezone(UTC)

    def closing(self, day: date) -> datetime:
        return datetime.combine(day, self.closes, self.zone).astimezone(UTC)

    def today(self, now: datetime) -> date:
        return now.astimezone(self.zone).date()

    def sessions(self, first: date, last: date) -> list[date]:
        """All trading days from the first to the last, both included."""
        count = (last - first).days + 1
        days = (first + n * ONE_DAY for n in range(count))
        return [day for day in days if self.trades_on(day)]

    def sessions_after(self, day: date) -> Iterator[date]:
        while True:
            day += ONE_DAY
            if self.trades_on(day):
                yield day

    def is_open(self, now: datetime) -> bool:
        """On a day with half a session until the usual close, so rather too long."""
        today = self.today(now)
        return self.trades_on(today) and self.opening(today) <= now < self.closing(today)

    def bells_since(self, day: date, now: datetime) -> int:
        """How many times a session has opened or closed after this day. Two moments with the
        same number have the same last close, and trading is on at both or at neither."""
        ended = sum(self.closing(s) <= now for s in self.sessions(day + ONE_DAY, self.today(now)))
        return 2 * ended + self.is_open(now)

    def ended_sessions(self, now: datetime) -> Iterator[date]:
        """Newest first."""
        day = self.today(now)
        while True:
            if self.trades_on(day) and self.closing(day) <= now:
                yield day
            day -= ONE_DAY


EXCHANGES = {
    Country.US: Exchange(
        name="New York (NYSE or Nasdaq)",
        currency="USD",
        zone=ZoneInfo("America/New_York"),
        opens=time(9, 30),
        closes=time(16, 0),
        holidays=NEW_YORK_HOLIDAYS,
    ),
    Country.DE: Exchange(
        name="Xetra",
        currency="EUR",
        zone=ZoneInfo("Europe/Berlin"),
        opens=time(9, 0),
        closes=time(17, 35),
        holidays=XETRA_HOLIDAYS,
    ),
}
