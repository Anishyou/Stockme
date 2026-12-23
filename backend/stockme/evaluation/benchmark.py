"""The score to beat: always forecasting the historical share of "yes"."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC
from itertools import groupby
from math import isfinite

from stockme.evaluation.events import Forecast, ReportedEvent


@dataclass(frozen=True, slots=True)
class Prior:
    """The share of "yes" assumed before any result, worth this many events."""

    share: float
    events: float

    def __post_init__(self) -> None:
        if not 0 < self.share < 1:
            raise ValueError(f"The prior share must be above 0 and below 1, got {self.share}")
        if not (isfinite(self.events) and self.events > 0):
            raise ValueError(f"The prior must be worth more than 0 events, got {self.events}")


DEFAULT_PRIOR = Prior(share=0.5, events=10)


def base_rate(events: Iterable[ReportedEvent], prior: Prior = DEFAULT_PRIOR) -> list[Forecast]:
    """What the base rate would have forecast for each event, oldest first.

    The result can be scored and compared like the forecasts of any version.
    Pass every known event, not only those that a version forecast.
    """
    ordered = sorted(events, key=lambda e: (e.reported_at.astimezone(UTC), e.id))
    if not ordered:
        raise ValueError("The base rate needs at least one event")
    repeated = [i for i, count in Counter(e.id for e in ordered).items() if count > 1]
    if repeated:
        raise ValueError(f"Event {min(repeated)} is listed more than once")

    seen: Counter[str] = Counter()
    yes: Counter[str] = Counter()
    forecasts: list[Forecast] = []
    # Reports from the same moment did not know each other's result, so they are
    # all forecast before any of them is counted.
    for _, group in groupby(ordered, key=lambda e: e.reported_at.astimezone(UTC)):
        simultaneous = list(group)
        for event in simultaneous:
            share = (prior.share * prior.events + yes[event.country]) / (
                prior.events + seen[event.country]
            )
            forecasts.append(Forecast(event=event, probability=share))
        for event in simultaneous:
            seen[event.country] += 1
            yes[event.country] += event.outcome
    return forecasts
