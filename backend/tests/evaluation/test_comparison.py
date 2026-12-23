import random
from math import sqrt
from random import Random
from typing import Any

import pytest
from samples import always, event, season, seasons

from stockme.evaluation import Forecast, ReportedEvent, Verdict, compare, results_needed
from stockme.evaluation.intervals import bootstrap_standard_error, t_critical

# "Always 90%" against "always 50%". On a yes the difference is 0.01 - 0.25 = -0.24,
# on a no it is 0.81 - 0.25 = 0.56. A season of 10 events with k yes therefore has a
# mean difference of (-0.24 k + 0.56 (10 - k)) / 10 = 0.56 - 0.08 k.


def test_clear_difference() -> None:
    # Seasons with 10, 10 and 9 yes: -0.24, -0.24, -0.16. Mean -0.64 / 3 = -0.21333.
    # Their standard deviation is 0.08 / sqrt(3) = 0.046188, so the standard error is
    # 0.046188 / sqrt(3) = 0.026667. Student's t for 2 degrees is 4.3027, which
    # reaches 0.11474 to each side: from -0.32807 to -0.09860.
    events = seasons((10, 0), (10, 0), (9, 1))
    result = compare(always(0.9, events), always(0.5, events))
    assert result.verdict is Verdict.FIRST_BETTER
    assert (result.shared_events, result.clusters) == (30, 3)
    assert result.mean_difference == pytest.approx(-0.64 / 3)
    assert result.interval is not None
    # The standard error comes from random redraws and is right to about 2%.
    assert result.interval.low == pytest.approx(-0.32807, abs=0.006)
    assert result.interval.high == pytest.approx(-0.09860, abs=0.006)
    # 0.026667 * sqrt(30) = 0.14606
    assert result.spread == pytest.approx(0.14606, rel=0.05)
    assert result.no_interval_because is None


def test_no_clear_difference_still_has_an_interval() -> None:
    # Seasons with 10, 9 and 8 yes: -0.24, -0.16, -0.08. Mean -0.16, standard error
    # 0.08 / sqrt(3) = 0.046188, reach 4.3027 * 0.046188 = 0.19873.
    events = seasons((10, 0), (9, 1), (8, 2))
    result = compare(always(0.9, events), always(0.5, events))
    assert result.verdict is Verdict.NO_CLEAR_DIFFERENCE
    assert result.interval is not None
    assert result.interval.low == pytest.approx(-0.35873, abs=0.01)
    assert result.interval.high == pytest.approx(0.03873, abs=0.01)


def test_seasons_count_by_their_events() -> None:
    # 30 events at 0.56 - 0.08 * 10 = -0.24 (all yes), and 10 events with 5 yes: 0.16.
    # Event-weighted: (30 * -0.24 + 10 * 0.16) / 40 = -0.14. Not (-0.24 + 0.16) / 2.
    events = seasons((20, 0), (10, 0), (5, 5))
    result = compare(always(0.9, events), always(0.5, events))
    assert result.mean_difference == pytest.approx(-0.14)


def test_only_shared_events_count() -> None:
    events = seasons((10, 0), (10, 0), (9, 1))
    # On its own extra events the first version is as wrong as possible.
    extra = always(0.0, season(9, yes=50))
    alone = compare(always(0.9, events), always(0.5, events))
    assert compare(always(0.9, events) + extra, always(0.5, events)) == alone


def test_countries_are_separate_clusters() -> None:
    american = seasons((10, 0), (9, 1))
    german = [
        ReportedEvent(e.id + 500, "DE", e.reported_at, e.outcome) for e in seasons((10, 0), (8, 2))
    ]
    events = american + german
    assert compare(always(0.9, events), always(0.5, events)).clusters == 4


@pytest.mark.parametrize(
    ("events", "because"),
    [
        (seasons((10, 0), (10, 0), (8, 1)), "Shared events: 29. At least 30"),
        (seasons((30, 0), (20, 10)), "per country: 2. At least 3"),
        (seasons((300, 100)), "per country: 1. At least 3"),
    ],
)
def test_too_little_data_is_not_called_no_difference(
    events: list[ReportedEvent], because: str
) -> None:
    result = compare(always(0.9, events), always(0.5, events))
    assert result.verdict is Verdict.NOT_ENOUGH_DATA
    assert (result.interval, result.spread) == (None, None)
    assert result.mean_difference is not None
    assert because in (result.no_interval_because or "")


def test_no_shared_events() -> None:
    result = compare(always(0.9, season(0, yes=40)), always(0.5, season(1, yes=40)))
    assert result.verdict is Verdict.NOT_ENOUGH_DATA
    assert (result.shared_events, result.mean_difference, result.interval) == (0, None, None)
    assert result.no_interval_because == "There are no shared events yet"


def test_seasons_without_any_spread_do_not_give_certainty() -> None:
    # Every season says -0.24. An interval from -0.24 to -0.24 would claim certainty.
    events = seasons((10, 0), (10, 0), (10, 0))
    result = compare(always(0.9, events), always(0.5, events))
    assert result.verdict is Verdict.NOT_ENOUGH_DATA
    assert "exactly the same difference" in (result.no_interval_because or "")


def test_a_version_does_not_differ_from_itself() -> None:
    events = seasons((10, 0), (5, 5), (8, 2))
    # 0.1 + 0.2 is 0.30000000000000004: rounding must not decide a verdict.
    result = compare(always(0.1 + 0.2, events), always(0.3, events))
    assert result.verdict is Verdict.NO_CLEAR_DIFFERENCE
    assert result.interval is not None
    assert (result.interval.low, result.interval.high) == (0, 0)


def test_a_dominating_season_does_not_hide_its_own_uncertainty() -> None:
    # Checked against another method, the jackknife: leave out one season at a time
    # and see how far the mean moves. One season holds 300 of 495 events. The two
    # agree to about 11% here. Without the correction for large clusters the
    # bootstrap would report only 55% of the jackknife's error.
    counts = [300] + [5] * 39
    sums = [300 * 0.3] + [5 * 0.1 * (-1) ** i for i in range(39)]
    mean = sum(sums) / 495
    without = [(sum(sums) - s) / (495 - n) for s, n in zip(sums, counts, strict=True)]
    jackknife = sqrt(39 / 40 * sum((m - mean) ** 2 for m in without))
    assert bootstrap_standard_error(sums, counts, seed=1) == pytest.approx(jackknife, rel=0.15)


def noisy_versions(rng: Random) -> tuple[list[Forecast], list[Forecast]]:
    events = [e for i in range(6) for e in season(i, rng.randrange(5, 40), rng.randrange(1, 20))]
    return (
        [Forecast(e, rng.random()) for e in events],
        [Forecast(e, rng.random()) for e in events],
    )


def test_order_side_and_random_state_do_not_matter() -> None:
    rng = Random(3)  # noqa: S311
    first, second = noisy_versions(rng)
    before = random.getstate()
    expected = compare(first, second)
    for _ in range(5):
        rng.shuffle(first)
        rng.shuffle(second)
        assert compare(first, second) == expected
    assert random.getstate() == before

    swapped = compare(second, first)
    assert expected.interval is not None and swapped.interval is not None
    assert expected.mean_difference is not None
    assert swapped.mean_difference == -expected.mean_difference
    assert (swapped.interval.low, swapped.interval.high) == (
        -expected.interval.high,
        -expected.interval.low,
    )


def test_bad_input_is_refused() -> None:
    good = always(0.5, [event(1), event(2)])
    with pytest.raises(ValueError, match="The first version has no forecasts"):
        compare([], good)
    with pytest.raises(ValueError, match="The second version has more than one forecast"):
        compare(good, good + good[:1])
    with pytest.raises(ValueError, match="Event 2 has a different result"):
        compare(good, always(0.5, [event(1), event(2, False)]))


def simulated_coverage(sizes: dict[str, int], quarters: int, repeats: int) -> float:
    """How often the interval holds a true difference that is known.

    A yes has the chance q = base + shift. The shift is shared by a whole season,
    so its events move together. The first version says base + 0.15, the second
    base - 0.05. The expected Brier score of p is (p - q)^2 + q (1 - q), so the
    expected difference is (0.15 - shift)^2 - (0.05 + shift)^2 = 0.02 - 0.4 shift.
    The shift averages zero, which leaves a true difference of 0.02.
    """
    rng = Random(4)  # noqa: S311
    held = 0
    for _ in range(repeats):
        first, second = [], []
        for quarter in range(quarters):
            for country, size in sizes.items():
                shift = rng.uniform(-0.1, 0.1)
                for e in season(quarter, size):
                    base = rng.choice([0.45, 0.55, 0.65])
                    number = e.id + (500 if country == "DE" else 0)
                    outcome = rng.random() < base + shift
                    reported = ReportedEvent(number, country, e.reported_at, outcome)
                    first.append(Forecast(reported, base + 0.15))
                    second.append(Forecast(reported, base - 0.05))
        interval = compare(first, second).interval
        held += interval is not None and interval.low <= 0.02 <= interval.high
    return held / repeats


@pytest.mark.parametrize(
    ("sizes", "quarters"),
    [({"US": 10}, 3), ({"US": 40, "DE": 10}, 3)],
    ids=["three small seasons", "six seasons of unequal size"],
)
def test_interval_holds_the_truth_about_as_often_as_it_claims(
    sizes: dict[str, int], quarters: int
) -> None:
    assert 0.92 <= simulated_coverage(sizes, quarters, repeats=400) <= 0.98


@pytest.mark.parametrize(
    ("degrees", "printed"),
    [(1, 12.706), (2, 4.303), (3, 3.182), (5, 2.571), (10, 2.228), (30, 2.042), (120, 1.980)],
)
def test_t_matches_the_printed_table(degrees: int, printed: float) -> None:
    assert t_critical(degrees) == pytest.approx(printed, abs=0.0006)


def test_results_needed() -> None:
    # The normal quantiles 1.95996 (95%, two sides) and 0.84162 (80% power) add up to
    # 2.80158, squared 7.8489. With spread 0.5 and difference 0.1: 7.8489 * 25 = 196.2.
    plan = results_needed(0.1, 0.5, events_so_far=50)
    assert (plan.estimated_total, plan.estimated_more, plan.power) == (197, 147, 0.8)
    assert plan.note.startswith("Estimate for a true difference of 0.1 and a spread of 0.5")
    # 7.8489 * (0.2 / 0.05)^2 = 125.6, whichever side is better.
    assert results_needed(-0.05, 0.2).estimated_total == 126
    assert results_needed(0.05, 0.2, events_so_far=500).estimated_more == 0
    # 7.8489 * (0.1 / 0.5)^2 = 0.3, but no verdict is given before 30 events.
    assert results_needed(0.5, 0.1).estimated_total == 30


@pytest.mark.parametrize(
    "bad",
    [(0, 0.2), (1.1, 0.2), (float("nan"), 0.2), (0.1, 0), (0.1, float("nan")), (0.1, 0.2, -1)],
)
def test_impossible_plan_is_refused(bad: Any) -> None:
    with pytest.raises(ValueError, match=r"must be|cannot be"):
        results_needed(*bad)
