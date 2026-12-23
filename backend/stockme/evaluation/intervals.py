"""A 95% interval for a mean whose events come in clusters.

The usual percentile bootstrap is far too narrow with few clusters: with three,
its "95%" interval holds the truth about 75% of the time. This one takes only the
standard error from the bootstrap and multiplies it by Student's t for the number
of clusters minus one, which is wide when there are few.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from math import atan, cos, fsum, pi, sin, sqrt
from random import Random
from statistics import stdev

CONFIDENCE = 0.95
RESAMPLES = 2000


@dataclass(frozen=True, slots=True)
class Interval:
    """Holds the true value in about 95% of cases."""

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
    rng = Random(seed)  # noqa: S311 - repeatable on purpose, not a secret
    means = []
    for _ in range(RESAMPLES):
        drawn = rng.choices(range(clusters), k=clusters)
        means.append(sum([deviations[i] for i in drawn]) / sum([counts[i] for i in drawn]))
    # Undoes the part of the division above that applies even to equal clusters,
    # where the result is the textbook standard error of the cluster means.
    return stdev(means) * sqrt((clusters - 1) / clusters)


@lru_cache
def t_critical(degrees: int) -> float:
    """How many standard errors a 95% interval reaches to each side."""
    low, high = 1.9, 13.0  # The answer is 12.7 for one degree and falls towards 1.96.
    for _ in range(60):
        middle = (low + high) / 2
        if _chance_within(middle, degrees) < CONFIDENCE:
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
