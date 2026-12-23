"""Is one version better than another, and how many results would show it?"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from math import ceil, fsum, isfinite, sqrt
from statistics import NormalDist

from stockme.evaluation.events import (
    Forecast,
    ForecastsByEvent,
    ReportedEvent,
    index_by_event,
    shared_events,
)
from stockme.evaluation.intervals import (
    CONFIDENCE,
    Interval,
    bootstrap_standard_error,
    t_critical,
)
from stockme.evaluation.scores import forecast_score

DEFAULT_SEED = 2027
MIN_CLUSTERS = 3
# In simulations with 3 to 15 events, "95%" intervals held the truth in only 73%
# to 92% of cases. From about 30 events on they do what they claim.
MIN_EVENTS = 30
POWER = 0.8
ROUNDING = 1e-12


class Verdict(StrEnum):
    FIRST_BETTER = "first_better"
    SECOND_BETTER = "second_better"
    # Enough data, but the interval includes zero. Not proof that both are equal.
    NO_CLEAR_DIFFERENCE = "no_clear_difference"
    # Nothing can be said yet, in either direction.
    NOT_ENOUGH_DATA = "not_enough_data"


@dataclass(frozen=True, slots=True)
class Comparison:
    """`mean_difference` is first minus second. Below zero, the first is better.

    `spread` is the standard error times the square root of the events. It
    includes the effect of clusters, so it is the right input for `results_needed`.
    """

    verdict: Verdict
    shared_events: int
    clusters: int
    mean_difference: float | None
    interval: Interval | None
    no_interval_because: str | None
    spread: float | None


@dataclass(frozen=True, slots=True)
class ResultsEstimate:
    """A rough plan, not a promise. `note` says what it assumes and belongs next to it."""

    estimated_total: int
    estimated_more: int
    power: float
    note: str


def compare(
    first: Iterable[Forecast], second: Iterable[Forecast], *, seed: int = DEFAULT_SEED
) -> Comparison:
    """Compare two versions on the events that both forecast."""
    one = index_by_event(first, "The first version")
    two = index_by_event(second, "The second version")
    return compare_on(shared_events([one, two]), one, two, seed)


def compare_on(
    events: Sequence[ReportedEvent], first: ForecastsByEvent, second: ForecastsByEvent, seed: int
) -> Comparison:
    by_cluster: defaultdict[str, list[float]] = defaultdict(list)
    for event in events:
        difference = forecast_score(first[event.id]) - forecast_score(second[event.id])
        by_cluster[event.cluster].append(difference)
    # Sorted, so that the same seed redraws the same clusters for any input order.
    clusters = [by_cluster[name] for name in sorted(by_cluster)]
    sums = [fsum(cluster) for cluster in clusters]
    mean = fsum(sums) / len(events) if events else None

    interval = spread = None
    because = too_little_data(len(events), len(clusters))
    if mean is not None and because is None:
        error = bootstrap_standard_error(sums, [len(c) for c in clusters], seed)
        interval = _interval(mean, error, len(clusters))
        if interval is not None:
            spread = error * sqrt(len(events))
        else:
            because = (
                "Every season shows exactly the same difference, "
                "so its uncertainty cannot be measured yet"
            )
    return Comparison(
        verdict=_verdict(interval),
        shared_events=len(events),
        clusters=len(clusters),
        mean_difference=mean,
        interval=interval,
        no_interval_because=because,
        spread=spread,
    )


def too_little_data(events: int, clusters: int) -> str | None:
    if events == 0:
        return "There are no shared events yet"
    if events < MIN_EVENTS:
        return f"Shared events: {events}. At least {MIN_EVENTS} are needed"
    if clusters < MIN_CLUSTERS:
        return (
            f"Seasons with shared events, counted per country: {clusters}. "
            f"At least {MIN_CLUSTERS} are needed"
        )
    return None


def _interval(mean: float, error: float, clusters: int) -> Interval | None:
    if error < ROUNDING:
        # Without any spread the interval would shrink to a point and claim
        # certainty. That is right only for two versions that say the same.
        return Interval(low=0.0, high=0.0) if abs(mean) < ROUNDING else None
    reach = t_critical(clusters - 1) * error
    # A difference between two Brier scores cannot be beyond -1 or 1.
    return Interval(low=max(mean - reach, -1.0), high=min(mean + reach, 1.0))


def _verdict(interval: Interval | None) -> Verdict:
    if interval is None:
        return Verdict.NOT_ENOUGH_DATA
    if interval.includes_zero:
        return Verdict.NO_CLEAR_DIFFERENCE
    return Verdict.FIRST_BETTER if interval.high < 0 else Verdict.SECOND_BETTER


def results_needed(
    true_difference: float, spread: float, events_so_far: int = 0
) -> ResultsEstimate:
    """Estimate how many shared events show a true difference in 80% of cases.

    Take `spread` from a `Comparison`, so that it includes the clusters.
    """
    if not 1e-6 <= abs(true_difference) <= 1:
        raise ValueError(
            f"The true difference must be between 0.000001 and 1 in size, got {true_difference}"
        )
    if not (isfinite(spread) and spread > 0):
        raise ValueError(f"The spread must be a number above 0, got {spread}")
    if events_so_far < 0:
        raise ValueError(f"The events so far cannot be negative, got {events_so_far}")
    normal = NormalDist()
    reach = normal.inv_cdf((1 + CONFIDENCE) / 2) + normal.inv_cdf(POWER)
    total = max(ceil((reach * spread / true_difference) ** 2), MIN_EVENTS)
    return ResultsEstimate(
        estimated_total=total,
        estimated_more=max(total - events_so_far, 0),
        power=POWER,
        note=(
            f"Estimate for a true difference of {abs(true_difference):g} and a spread of "
            f"{spread:g}. New results must come from new seasons as well, and with few "
            "seasons more are needed"
        ),
    )
