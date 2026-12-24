"""The score to beat: always forecasting the historical share of "yes"."""

from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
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

    times: defaultdict[str, list[datetime]] = defaultdict(list)
    yes: defaultdict[str, list[int]] = defaultdict(lambda: [0])
    for event in ordered:
        times[event.country].append(event.reported_at)
        yes[event.country].append(yes[event.country][-1] + event.outcome)

    forecasts: list[Forecast] = []
    for event in ordered:
        # Reports from the same moment did not know each other's result. A question that ran
        # for weeks only knows what was known when it was asked.
        known = bisect_left(times[event.country], event.asked_at or event.reported_at)
        share = (prior.share * prior.events + yes[event.country][known]) / (prior.events + known)
        forecasts.append(Forecast(event=event, probability=share))
    return forecasts
