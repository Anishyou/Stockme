"""Which forecasts count, and what the answer was. Pure rules, fixed before any result."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from stockme.evaluation import Forecast, ReportedEvent
from stockme.lab.records import Asked, KnownResult, LockedForecast, Records


class LeftOut(StrEnum):
    """Why a forecast is not scored. Each has one reason, the first that fits from the top."""

    NOT_FIRST_RUN = "not_first_run"
    LOCKED_LATE = "locked_late"
    # The source of the calendar says that the report was out by then, and we say it was not.
    TIME_DISPUTED = "time_disputed"
    NOT_REPORTED_YET = "not_reported_yet"
    # Overdue. Many of these may mean that only welcome results were recorded.
    RESULT_MISSING = "result_missing"
    # The result is on another basis, in another currency or about another index.
    DOES_NOT_MATCH = "does_not_match"


class Call(StrEnum):
    """Whether the forecast was on the right side."""

    RIGHT = "right"
    WRONG = "wrong"
    NO_CALL = "no_call"  # Exactly 50% takes no side.


@dataclass(frozen=True, slots=True)
class Scored:
    """A forecast that counts, with the answer to exactly what it was asked."""

    forecast: LockedForecast
    event: ReportedEvent

    @property
    def call(self) -> Call:
        if self.forecast.median == 0.5:
            return Call.NO_CALL
        return Call.RIGHT if (self.forecast.median > 0.5) == self.event.outcome else Call.WRONG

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
        period=result.period,
    )


def count_forecasts(records: Records) -> dict[str, Counted]:
    """What counts of each version."""
    versions: defaultdict[str, Counted] = defaultdict(Counted)
    for forecast, judged in judge_forecasts(records):
        counted = versions[forecast.version]
        if isinstance(judged, LeftOut):
            counted.left_out[judged] += 1
        else:
            counted.scored[forecast.event_id] = judged
    return dict(versions)


def judge_forecasts(records: Records) -> Iterator[tuple[LockedForecast, Scored | LeftOut]]:
    """What became of each forecast. The records of an event must hold all its forecasts of
    this question, or else the first one is unknown."""
    first = first_to_lock(records.forecasts)
    for forecast in records.forecasts:
        judged = _judge(forecast, records.results, first)
        yield forecast, judged if isinstance(judged, LeftOut) else Scored(forecast, judged)


def first_to_lock(forecasts: Iterable[LockedForecast]) -> set[int]:
    """The ids of those that count for their version, one for each event. All have to be about
    the same question, in the order in which they were locked."""
    first: dict[tuple[str, int], int] = {}
    for forecast in forecasts:
        first.setdefault((forecast.version, forecast.event_id), forecast.id)
    return set(first.values())


def answered_before(forecasts: Iterable[LockedForecast]) -> set[int]:
    """The ids of those of one model alone whose model had already answered the same event alone,
    in whatever lineup. A new lineup is no new model, and its answer can be guessed by then. The
    order is that of `first_to_lock`."""
    seen: set[tuple[str, int]] = set()
    again = set()
    for forecast in forecasts:
        if forecast.one_model:
            answer = (forecast.one_model, forecast.event_id)
            if answer in seen:
                again.add(forecast.id)
            seen.add(answer)
    return again


def _judge(
    forecast: LockedForecast, results: Mapping[int, KnownResult], first: set[int]
) -> ReportedEvent | LeftOut:
    # The first to lock counts even if it cannot be scored. Falling back to a later
    # one would choose between forecasts by looking at the result.
    if forecast.id not in first:
        return LeftOut.NOT_FIRST_RUN
    if not forecast.locked_in_time:
        return LeftOut.LOCKED_LATE
    if forecast.time_disputed:
        return LeftOut.TIME_DISPUTED
    result = results.get(forecast.event_id)
    if result is None:
        return LeftOut.RESULT_MISSING if forecast.reported else LeftOut.NOT_REPORTED_YET
    return reported_event(result, forecast.asked) or LeftOut.DOES_NOT_MATCH
