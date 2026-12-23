"""A 95% interval for a mean whose events come in clusters.

The usual percentile bootstrap is far too narrow with few clusters: with three,
its "95%" interval holds the truth about 75% of the time. This one takes only the
standard error from the bootstrap and multiplies it by Student's t, which is wide
when there are few clusters or when a few large ones hold most of the events.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from math import atan, cos, fsum, pi, sin, sqrt
from random import Random

CONFIDENCE = 0.95
RESAMPLES = 2000


@dataclass(frozen=True, slots=True)
class Interval:
    """Holds the true value in about 95% of cases, unless its owner states another share."""

    low: float
    high: float

    @property
    def includes_zero(self) -> bool:
        return self.low <= 0 <= self.high


def bootstrap_standard_error(sums: Sequence[float], counts: Sequence[int], seed: int) -> float:
    """The uncertainty of sum(sums) / sum(counts) when whole clusters are redrawn.

    A cluster is only its sum and its number of events, so the cost does not
    depend on how many events there are.
    """
    clusters = len(sums)
    total = sum(counts)
    mean = fsum(sums) / total
    # A large cluster pulls the mean towards itself and so looks too close to it.
    # Dividing by the share of all other clusters gives its distance from them.
    deviations = [(s - n * mean) / (1 - n / total) for s, n in zip(sums, counts, strict=True)]
    redrawn = [sum([deviations[i] for i in drawn]) for drawn in _redraws(clusters, seed)]
    centre = fsum(redrawn) / RESAMPLES
    deviation = sqrt(fsum([(r - centre) ** 2 for r in redrawn]) / (RESAMPLES - 1))
    # Divided by all events, not by the number redrawn: a redraw of only tiny
    # clusters would divide by almost nothing and swamp all the others.
    #
    # The root undoes the part of the division above that applies even to equal clusters,
    # where the result is the textbook standard error of the cluster means.
    return deviation / total * sqrt((clusters - 1) / clusters)


@lru_cache(maxsize=4)
def _redraws(clusters: int, seed: int) -> list[list[int]]:
    """Kept, because every comparison on a leaderboard redraws in the same way."""
    rng = Random(seed)  # noqa: S311 - repeatable on purpose, not a secret
    return [rng.choices(range(clusters), k=clusters) for _ in range(RESAMPLES)]


def effective_clusters(counts: Sequence[int]) -> float:
    """How many equally large clusters would say as much as these. Never more than there are."""
    return sum(counts) ** 2 / sum(n * n for n in counts)


def degrees_of_freedom(effective: float) -> int:
    """Clusters minus one, counting only what the clusters are worth.

    One huge cluster is worth little more than one, which would leave no degrees
    at all. Student's t for one degree is already so wide (12.7 standard errors)
    that it stays honest there, so the count never goes below two.
    """
    return max(round(effective), 2) - 1


@lru_cache
def t_critical(degrees: int, confidence: float) -> float:
    """How many standard errors an interval reaches to each side."""
    # Beyond 1000 degrees the answer changes by less than 0.2%.
    degrees = min(degrees, 1000)
    low, high = 0.0, 1.0
    while _chance_within(high, degrees) < confidence:
        low, high = high, high * 2
    for _ in range(50):
        middle = (low + high) / 2
        if _chance_within(middle, degrees) < confidence:
            low = middle
        else:
            high = middle
    return high


def _chance_within(t: float, degrees: int) -> float:
    """Chance that Student's t is between -t and t (Abramowitz and Stegun 26.7.3, 26.7.4)."""
    odd = degrees % 2
    angle = atan(t / sqrt(degrees))
    term = cos(angle) if odd else 1.0
    series = 0.0
    for k in range(2 + odd, degrees + 1, 2):
        series += term
        term *= (k - 1) / k * cos(angle) ** 2
    return (angle + sin(angle) * series) * 2 / pi if odd else sin(angle) * series
