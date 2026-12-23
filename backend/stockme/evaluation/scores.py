"""How good forecasts are, and whether they are honest about their confidence."""

from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from math import fsum

from stockme.evaluation.events import Forecast, check_probability, index_by_event

GROUPS = 10
BORDERS = [i / GROUPS for i in range(GROUPS + 1)]


@dataclass(frozen=True, slots=True)
class VersionScore:
    """Lower is better: 0 is perfect, and always saying 50% scores 0.25."""

    mean_brier: float
    events: int


@dataclass(frozen=True, slots=True)
class CalibrationGroup:
    """Forecasts from `low` up to, but not including, `high`. The last group includes 1.

    An empty group has no mean and no share, rather than a misleading 0.
    """

    low: float
    high: float
    forecasts: int
    mean_forecast: float | None
    share_of_yes: float | None


def brier_score(probability: float, outcome: bool) -> float:
    check_probability(probability)
    if not isinstance(outcome, bool):
        raise ValueError(f"A result must be True or False, got {outcome!r}")
    return (probability - outcome) ** 2


def forecast_score(forecast: Forecast) -> float:
    return brier_score(forecast.probability, forecast.event.outcome)


# fsum is exact, so the order of the forecasts cannot change a result.
def version_score(forecasts: Iterable[Forecast]) -> VersionScore:
    scores = [forecast_score(f) for f in index_by_event(forecasts, "This version").values()]
    return VersionScore(mean_brier=fsum(scores) / len(scores), events=len(scores))


def calibration(forecasts: Iterable[Forecast]) -> list[CalibrationGroup]:
    """Ten equally wide groups, always all ten, from low to high."""
    members: list[list[Forecast]] = [[] for _ in range(GROUPS)]
    for forecast in index_by_event(forecasts, "This version").values():
        # Comparing with the borders avoids the rounding of probability * 10.
        group = bisect_right(BORDERS, forecast.probability) - 1
        members[min(group, GROUPS - 1)].append(forecast)
    return [
        CalibrationGroup(
            low=BORDERS[i],
            high=BORDERS[i + 1],
            forecasts=len(group),
            mean_forecast=fsum(f.probability for f in group) / len(group) if group else None,
            share_of_yes=sum(f.event.outcome for f in group) / len(group) if group else None,
        )
        for i, group in enumerate(members)
    ]
