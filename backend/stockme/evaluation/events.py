"""What the scoring works on: events with a known result, and forecasts of them."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True, slots=True)
class ReportedEvent:
    """An earnings report, or the close of a day, whose yes-or-no question has been answered.

    Questions about closes also say when they were asked, because many of them run at the
    same time, and to which `period` they belong. Those of one period move together.
    """

    id: int
    country: str
    reported_at: datetime
    outcome: bool
    asked_at: datetime | None = None
    period: str | None = None

    def __post_init__(self) -> None:
        # None would otherwise count as "no" for an event that is still open.
        if not isinstance(self.outcome, bool):
            raise ValueError(f"Event {self.id} needs a result of True or False to be scored")
        if self.reported_at.utcoffset() is None:
            raise ValueError(f"Event {self.id} needs a report time with a time zone")
        if self.asked_at is not None and self.asked_at.utcoffset() is None:
            raise ValueError(f"Event {self.id} needs a time with a time zone when it was asked")

    @property
    def cluster(self) -> str:
        """Reports that move together: same country, same calendar quarter of the report.

        The date of the report counts, not the fiscal period. Companies whose
        fiscal years differ still report into the same market.
        """
        if self.period is not None:
            return self.period
        at = self.reported_at.astimezone(UTC)
        return f"{self.country} {at.year}-Q{(at.month + 2) // 3}"


@dataclass(frozen=True, slots=True)
class Forecast:
    """The probability of "yes" that was locked before the report."""

    event: ReportedEvent
    probability: float

    def __post_init__(self) -> None:
        check_probability(self.probability)


ForecastsByEvent = Mapping[int, Forecast]


def check_probability(value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, float | int):
        raise ValueError(f"A probability must be a plain number, got {value!r}")
    # Written this way round, the check also refuses NaN.
    if not 0 <= value <= 1:
        raise ValueError(f"A probability must be between 0 and 1, got {value}")


def index_by_event(forecasts: Iterable[Forecast], owner: str) -> dict[int, Forecast]:
    indexed: dict[int, Forecast] = {}
    for forecast in forecasts:
        if forecast.event.id in indexed:
            raise ValueError(f"{owner} has more than one forecast for event {forecast.event.id}")
        indexed[forecast.event.id] = forecast
    if not indexed:
        raise ValueError(f"{owner} has no forecasts to score")
    return indexed


def shared_events(versions: Iterable[ForecastsByEvent]) -> list[ReportedEvent]:
    """The events that every version forecast."""
    first, *others = versions
    shared = [f.event for i, f in first.items() if all(i in other for other in others)]
    for event in shared:
        for other in others:
            if other[event.id].event != event:
                raise ValueError(
                    f"Event {event.id} has a different result, country or time in two versions"
                )
    return shared
