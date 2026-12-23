"""Which forecasts count, and what the answer was. Pure rules, fixed before any result."""

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from stockme.evaluation import Forecast, ReportedEvent
from stockme.lab.records import Asked, KnownResult, LockedForecast, Records


class LeftOut(StrEnum):
    """Why a forecast is not scored. Each has one reason, the first that fits from the top."""

    NOT_FIRST_RUN = "not_first_run"
    LOCKED_LATE = "locked_late"
    NOT_REPORTED_YET = "not_reported_yet"
    # Overdue. Many of these may mean that only welcome results were recorded.
    RESULT_MISSING = "result_missing"
    # The result is on another basis, in another currency or about another index.
    DOES_NOT_MATCH = "does_not_match"


@dataclass(frozen=True, slots=True)
class Scored:
    """A forecast that counts, with the answer to exactly what it was asked."""

    forecast: LockedForecast
    event: ReportedEvent

    @property
    def median(self) -> Forecast:
        """The one that counts."""
        return Forecast(self.event, self.forecast.median)


@dataclass(slots=True)
class Counted:
    """All forecasts of one version: scored, by event, or left out for a reason."""

    scored: dict[int, Scored] = field(default_factory=dict)
    left_out: Counter[LeftOut] = field(default_factory=Counter)

    @property
    def medians(self) -> dict[int, Forecast]:
        return {event_id: scored.median for event_id, scored in self.scored.items()}


def reported_event(result: KnownResult, asked: Asked) -> ReportedEvent | None:
    """The event with its yes or no, or nothing if the result does not answer this question."""
    if result.measure != asked.measure:
        return None
    to_beat = asked.estimate if result.index_change is None else result.index_change
    if to_beat is None:
        raise ValueError(f"Event {result.event_id} has nothing to beat")
    return ReportedEvent(
        id=result.event_id,
        country=result.country,
        reported_at=result.reported_at,
        outcome=result.value > to_beat,  # Exactly as much is a no.
    )


def count_forecasts(records: Records) -> dict[str, Counted]:
    """What counts of each version."""
    versions: defaultdict[str, Counted] = defaultdict(Counted)
    seen: set[tuple[str, int]] = set()
    for forecast in records.forecasts:
        counted = versions[forecast.version]
        judged = _judge(forecast, records.results, seen)
        if isinstance(judged, LeftOut):
            counted.left_out[judged] += 1
        else:
            counted.scored[forecast.event_id] = Scored(forecast, judged)
    return dict(versions)


def _judge(
    forecast: LockedForecast, results: Mapping[int, KnownResult], seen: set[tuple[str, int]]
) -> ReportedEvent | LeftOut:
    # The first to lock counts even if it cannot be scored. Falling back to a later
    # one would choose between forecasts by looking at the result.
    if (forecast.version, forecast.event_id) in seen:
        return LeftOut.NOT_FIRST_RUN
    seen.add((forecast.version, forecast.event_id))
    if not forecast.locked_in_time:
        return LeftOut.LOCKED_LATE
    result = results.get(forecast.event_id)
    if result is None:
        return LeftOut.RESULT_MISSING if forecast.reported else LeftOut.NOT_REPORTED_YET
    return reported_event(result, forecast.asked) or LeftOut.DOES_NOT_MATCH
