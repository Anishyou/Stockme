from math import sqrt
from random import Random
from typing import Any

import pytest
from samples import always, season, seasons

from stockme.evaluation import Comparison, ReportedEvent, Verdict, compare, results_needed

# "Always 90%" against "always 50%" differs by -0.24 on a yes and 0.56 on a no.


def compared(*yes_and_no: tuple[int, int]) -> Comparison:
    events = seasons(*yes_and_no)
    return compare(always(0.9, events), always(0.5, events))


UNDECIDED = compared((10, 0), (9, 1), (8, 2))
DECIDED = compared((10, 0), (10, 0), (9, 1))

# If 85% are yes, the mean difference is 0.85 * -0.24 + 0.15 * 0.56 = -0.12, and its
# spread per event is 0.8 * sqrt(0.85 * 0.15) = 0.28566. (0.28566 / 0.12)^2 = 5.6667.
TRUE_DIFFERENCE = 0.12
SPREAD = 0.8 * sqrt(0.85 * 0.15)


def test_plan_counts_the_seasons_that_the_results_will_fill() -> None:
    # Seasons of 10 events. 66 events are 6.6 seasons, counted as 7: 6 degrees, where
    # Student's t is 2.4469 for the interval and 0.9057 for 80% power.
    # (2.4469 + 0.9057)^2 * 5.6667 = 63.7, which 66 events reach.
    # 65 events count as 6 seasons: (2.5706 + 0.9195)^2 * 5.6667 = 69.0, too many.
    plan = results_needed(TRUE_DIFFERENCE, UNDECIDED, spread=SPREAD)
    assert (plan.estimated_total, plan.estimated_more, plan.power) == (66, 36, 0.8)
    assert plan.note.startswith("Estimate for a true difference of 0.12 and a spread of 0.286")
    # The side does not matter.
    assert results_needed(-TRUE_DIFFERENCE, UNDECIDED, spread=SPREAD) == plan


def test_planned_number_of_results_has_the_promised_power() -> None:
    rng = Random(7)  # noqa: S311
    decided = 0
    for _ in range(400):
        events = [
            ReportedEvent(e.id, e.country, e.reported_at, rng.random() < 0.85)
            for i, size in enumerate((10, 10, 10, 9, 9, 9, 9))
            for e in season(i, size)
        ]
        result = compare(always(0.9, events), always(0.5, events))
        decided += result.verdict is Verdict.FIRST_BETTER
    assert 0.74 <= decided / 400 <= 0.86


def test_measured_spread_is_used_by_default() -> None:
    assert results_needed(0.02, UNDECIDED) == results_needed(
        0.02, UNDECIDED, spread=UNDECIDED.spread
    )


def test_never_zero_more_while_undecided() -> None:
    # A difference of 0.5 would need only the minimum of 30 events, which are there.
    # It has not shown, so the answer is one more season of 10 and a warning.
    plan = results_needed(0.5, UNDECIDED)
    assert (plan.estimated_total, plan.estimated_more) == (30, 10)
    assert "may be smaller" in plan.note

    settled = results_needed(0.5, DECIDED)
    assert (settled.estimated_total, settled.estimated_more) == (30, 0)
    assert "may be smaller" not in settled.note


def test_plan_includes_the_three_seasons_that_an_interval_needs() -> None:
    plan = results_needed(0.5, compared((30, 10)), spread=0.1)
    assert (plan.estimated_total, plan.estimated_more) == (120, 80)


def test_a_few_extra_german_events_do_not_multiply_the_plan() -> None:
    # Checked with the jackknife, these three events raise the squared error by a quarter.
    american = seasons((120, 30), (115, 35), (110, 40))
    german = [
        ReportedEvent(e.id + 500, "DE", e.reported_at, e.outcome)
        for e in seasons((1, 0), (0, 1), (0, 1))
    ]
    without = compare(always(0.6, american), always(0.5, american))
    both = american + german
    together = compare(always(0.6, both), always(0.5, both))
    assert results_needed(0.01, together).estimated_total == pytest.approx(
        results_needed(0.01, without).estimated_total, rel=0.25
    )


@pytest.mark.parametrize("difference", [0, 1e-9, 1.1, float("nan")])
def test_impossible_difference_is_refused(difference: float) -> None:
    with pytest.raises(ValueError, match="The true difference must be"):
        results_needed(difference, UNDECIDED)


@pytest.mark.parametrize("spread", [0, -1, float("nan"), float("inf")])
def test_impossible_spread_is_refused(spread: float) -> None:
    with pytest.raises(ValueError, match="The spread must be"):
        results_needed(0.1, UNDECIDED, spread=spread)


def test_plan_without_a_basis_is_refused() -> None:
    few = compared((5, 5))
    with pytest.raises(ValueError, match="no measured spread yet"):
        results_needed(0.1, few)
    nothing_shared: Any = compare(always(0.9, season(0, 40)), always(0.5, season(1, 40)))
    with pytest.raises(ValueError, match="at least one shared event"):
        results_needed(0.1, nothing_shared, spread=0.2)
