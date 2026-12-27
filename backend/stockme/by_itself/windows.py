"""When a forecast starts by itself. The reasons are in docs/specs/044-forecasts-by-itself.md."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from stockme.questions.calendar import ONE_DAY, Exchange, OutsideCalendar

# A computer that is on for a part of each day gets its chance, whenever the report is due.
SHORTEST = timedelta(hours=12)
# For the longest run and one model alone after it. The deadline itself is watched as always.
ROOM_TO_WORK = timedelta(hours=2)
WEEK = 7 * ONE_DAY


@dataclass(frozen=True)
class Window:
    opens: datetime
    ends: datetime  # Nothing starts from here on.
    news_of: date  # The day (UTC) whose collection it waits for,

    @property
    def waits_until(self) -> datetime:
        """but not for longer than this, because a source can be away or have no calls left."""
        return self.opens + (self.ends - self.opens) / 2


def before_report(report_at: datetime) -> Window:
    """Opens with the last day of the collections (UTC) that leaves enough time."""
    day = (report_at - SHORTEST).astimezone(UTC).date()
    return Window(datetime.combine(day, time(), UTC), report_at - ROOM_TO_WORK, day)


def after_week(exchange: Exchange, last_session: date) -> Window:
    """While the exchange is closed between two weeks."""
    closing = exchange.closing(last_session)
    opening = exchange.opening(next(exchange.sessions_after(last_session)))
    return Window(closing, opening - ROOM_TO_WORK, closing.date() + ONE_DAY)


def weeks(exchange: Exchange, first: datetime, last: datetime) -> Iterator[tuple[date, Window]]:
    """The last session of each week whose window is open at some time between the two moments. It
    ends where the calendar does."""
    monday = exchange.today(first)
    monday -= monday.weekday() * ONE_DAY + WEEK  # That window can still be open.
    try:
        while exchange.opening(monday) <= last:
            if sessions := exchange.sessions(monday, monday + 4 * ONE_DAY):
                window = after_week(exchange, sessions[-1])
                if window.ends > first and window.opens <= last:
                    yield sessions[-1], window
            monday += WEEK
    except OutsideCalendar:
        return
