"""How many results would it take to show a difference?"""

from dataclasses import dataclass
from math import ceil, isfinite, sqrt

from stockme.evaluation.comparison import MIN_CLUSTERS, MIN_EVENTS, Comparison, Verdict
from stockme.evaluation.intervals import CONFIDENCE, degrees_of_freedom, t_critical

POWER = 0.8


@dataclass(frozen=True, slots=True)
class ResultsEstimate:
    """A rough plan, not a promise. `note` says what it assumes and belongs next to it."""

    estimated_total: int
    estimated_more: int
    power: float
    note: str


def results_needed(
    true_difference: float, so_far: Comparison, spread: float | None = None
) -> ResultsEstimate:
    """Estimate how many shared events show a true difference in 80% of cases.

    New results are assumed to arrive in seasons like those so far. The spread
    measured so far is used unless another one is given. As long as `so_far` is
    undecided, the answer is at least one more season and never zero.
    """
    if not 1e-6 <= abs(true_difference) <= 1:
        raise ValueError(
            f"The true difference must be between 0.000001 and 1 in size, got {true_difference}"
        )
    if so_far.shared_events == 0:
        raise ValueError("A plan needs at least one shared event, to know how seasons look")
    if spread is None:
        spread = so_far.spread
    if spread is None:
        raise ValueError("This comparison has no measured spread yet, so state one to plan with")
    if not (isfinite(spread) and spread > 0):
        raise ValueError(f"The spread must be a number above 0, got {spread}")

    season = so_far.shared_events / so_far.clusters
    minimum = max(MIN_EVENTS, ceil(MIN_CLUSTERS * season))
    total = _smallest_enough(abs(true_difference) / spread, so_far, minimum)
    more = max(total - so_far.shared_events, 0)
    note = (
        f"Estimate for a true difference of {abs(true_difference):g} and a spread of "
        f"{spread:.3g}, if new results come in new {so_far.cluster_name}s like those so far"
    )
    undecided = so_far.verdict in (Verdict.NO_CLEAR_DIFFERENCE, Verdict.NOT_ENOUGH_DATA)
    if undecided and more == 0:
        more = ceil(season)
        note += (
            ". The results so far would already show such a difference in most cases, "
            "so the true one may be smaller"
        )
    return ResultsEstimate(estimated_total=total, estimated_more=more, power=POWER, note=note)


def _smallest_enough(difference_per_spread: float, so_far: Comparison, minimum: int) -> int:
    def enough(events: int) -> bool:
        effective = so_far.effective_clusters * events / so_far.shared_events
        degrees = degrees_of_freedom(effective)
        # The interval must stay clear of zero even if luck takes away as much as
        # it does in one case of five. 60% within both sides is 80% on one side.
        reach = t_critical(degrees, CONFIDENCE) + t_critical(degrees, 2 * POWER - 1)
        return sqrt(events) * difference_per_spread >= reach

    high = minimum
    while not enough(high):
        high *= 2
    low = minimum - 1
    while high - low > 1:
        middle = (low + high) // 2
        if enough(middle):
            high = middle
        else:
            low = middle
    return high
