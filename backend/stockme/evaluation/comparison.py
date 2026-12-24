"""Is one version better than another?"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from math import fsum, sqrt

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
    degrees_of_freedom,
    effective_clusters,
    t_critical,
)
from stockme.evaluation.scores import forecast_score

DEFAULT_SEED = 2027
# Counts actual seasons, however small. Two seasons cannot show whether one of
# them is unusual. Three of very unequal size can, but are worth fewer, and pay
# for it with a wider interval (see degrees_of_freedom) instead of being refused.
MIN_CLUSTERS = 3
# In simulations with 3 to 15 events, "95%" intervals held the truth in only 73%
# to 92% of cases. With 30 events it was mostly 93% to 96%, but as low as 84%
# when 94% of the outcomes were a yes. 30 is a minimum, not a guarantee.
MIN_EVENTS = 30
ROUNDING = 1e-12
SEASON, PERIOD = "season", "period"
CLUSTERS = {
    SEASON: "Seasons with shared events, counted per country",
    PERIOD: "Separate periods with shared questions",
}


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

    `effective_clusters` is how many equally large clusters would say as much: six
    seasons of which three are tiny are worth about three. `spread` is the standard
    error times the square root of the events, so it includes the effect of clusters.
    `cluster_name` is what a cluster is called: a season for reports, a period for closes.
    """

    verdict: Verdict
    shared_events: int
    clusters: int
    effective_clusters: float
    mean_difference: float | None
    interval: Interval | None
    no_interval_because: str | None
    spread: float | None
    cluster_name: str = SEASON


def compare(
    first: Iterable[Forecast], second: Iterable[Forecast], *, seed: int = DEFAULT_SEED
) -> Comparison:
    """Compare two versions on the events that both forecast."""
    one = index_by_event(first, "The first version")
    two = index_by_event(second, "The second version")
    return compare_on(shared_events([one, two]), one, two, seed)


def compare_on(
    events: Sequence[ReportedEvent],
    first: ForecastsByEvent,
    second: ForecastsByEvent,
    seed: int,
    confidence: float = CONFIDENCE,
) -> Comparison:
    by_cluster: defaultdict[str, list[float]] = defaultdict(list)
    for event in events:
        difference = forecast_score(first[event.id]) - forecast_score(second[event.id])
        by_cluster[event.cluster].append(difference)
    # Sorted, so that the same seed redraws the same clusters for any input order.
    clusters = [by_cluster[name] for name in sorted(by_cluster)]
    sums = [fsum(cluster) for cluster in clusters]
    counts = [len(cluster) for cluster in clusters]
    effective = effective_clusters(counts) if events else 0.0
    mean = fsum(sums) / len(events) if events else None

    interval = spread = None
    name = cluster_name(events)
    because = too_little_data(len(events), len(clusters), name)
    if mean is not None and because is None:
        error = bootstrap_standard_error(sums, counts, seed)
        if all(abs(d) < ROUNDING for cluster in clusters for d in cluster):
            # The versions say the same about every event.
            interval, spread = Interval(low=0.0, high=0.0), 0.0
        elif error >= ROUNDING:
            reach = t_critical(degrees_of_freedom(effective), confidence) * error
            # A difference between two Brier scores cannot be beyond -1 or 1.
            interval = Interval(low=max(mean - reach, -1.0), high=min(mean + reach, 1.0))
            spread = error * sqrt(len(events))
        else:
            # An interval would shrink to a point and claim certainty, even if
            # that point is zero because the differences happen to cancel.
            because = (
                f"Every {name} shows exactly the same difference, "
                "so its uncertainty cannot be measured yet"
            )
    return Comparison(
        verdict=_verdict(interval),
        shared_events=len(events),
        clusters=len(clusters),
        effective_clusters=effective,
        mean_difference=mean,
        interval=interval,
        no_interval_because=because,
        spread=spread,
        cluster_name=name,
    )


def cluster_name(events: Sequence[ReportedEvent]) -> str:
    return PERIOD if any(event.period is not None for event in events) else SEASON


def too_little_data(events: int, clusters: int, name: str = SEASON) -> str | None:
    if events == 0:
        return "There are no shared events yet"
    if events < MIN_EVENTS:
        return f"Shared events: {events}. At least {MIN_EVENTS} are needed"
    if clusters < MIN_CLUSTERS:
        return f"{CLUSTERS[name]}: {clusters}. At least {MIN_CLUSTERS} are needed"
    return None


def _verdict(interval: Interval | None) -> Verdict:
    if interval is None:
        return Verdict.NOT_ENOUGH_DATA
    if interval.includes_zero:
        return Verdict.NO_CLEAR_DIFFERENCE
    return Verdict.FIRST_BETTER if interval.high < 0 else Verdict.SECOND_BETTER
