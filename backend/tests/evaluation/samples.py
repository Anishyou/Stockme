"""Small invented events and forecasts for the scoring tests."""

from collections.abc import Iterable
from datetime import UTC, datetime

from stockme.evaluation import Forecast, ReportedEvent


def event(
    number: int, outcome: bool = True, country: str = "US", at: datetime | None = None
) -> ReportedEvent:
    return ReportedEvent(number, country, at or datetime(2027, 2, 1, tzinfo=UTC), outcome)


def season(index: int, yes: int, no: int = 0, country: str = "US") -> list[ReportedEvent]:
    """One cluster: a quarter counted from 2027-Q1, with event numbers from index * 1000."""
    at = datetime(2027 + index // 4, 3 * (index % 4) + 2, 1, tzinfo=UTC)
    outcomes = [True] * yes + [False] * no
    return [event(index * 1000 + i, outcome, country, at) for i, outcome in enumerate(outcomes)]


def seasons(*yes_and_no: tuple[int, int]) -> list[ReportedEvent]:
    return [e for i, (yes, no) in enumerate(yes_and_no) for e in season(i, yes, no)]


def always(probability: float, events: Iterable[ReportedEvent]) -> list[Forecast]:
    return [Forecast(e, probability) for e in events]
