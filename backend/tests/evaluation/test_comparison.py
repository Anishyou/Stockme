import random
from datetime import UTC, datetime, timedelta
from math import sqrt
from random import Random

import pytest
from samples import always, event, season, seasons

from stockme.evaluation import Forecast, ReportedEvent, Verdict, compare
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


def test_unequal_seasons_count_as_fewer() -> None:
    # Three quarters with 400 American and 20 German reports: six clusters, but the
    # small ones say little. (3 * 420)^2 / (3 * 400^2 + 3 * 20^2) = 3.299, so the
    # interval uses Student's t for 3 - 1 = 2 degrees, 4.3027, and not 2.571 for 5.
    american = seasons((330, 70), (350, 50), (340, 60))
    german = [e for i, yes in enumerate((15, 18, 16)) for e in season(4 + i, yes, 20 - yes)]
    events = american + german
    result = compare(always(0.9, events), always(0.5, events))
    assert (result.clusters, result.effective_clusters) == (6, pytest.approx(3.299, abs=0.001))
    assert result.interval is not None and result.spread is not None
    reach = (result.interval.high - result.interval.low) / 2
    assert reach / (result.spread / sqrt(1260)) == pytest.approx(4.3027, abs=0.001)


def test_one_huge_season_still_leaves_a_very_wide_interval() -> None:
    # 520^2 / (500^2 + 2 * 10^2) = 1.08. The count never falls below 2: one degree, 12.706.
    events = seasons((400, 100), (9, 1), (7, 3))
    result = compare(always(0.6, events), always(0.5, events))
    assert result.interval is not None and result.spread is not None
    reach = (result.interval.high - result.interval.low) / 2
    assert reach / (result.spread / sqrt(520)) == pytest.approx(12.706, abs=0.001)


def test_interval_stays_within_what_brier_scores_allow() -> None:
    # Always sure of yes against always sure of no: -1, 0 and 1 in the three seasons.
    # Mean 0, standard error 1 / sqrt(3), reach 2.48, but no difference is beyond 1.
    events = seasons((10, 0), (5, 5), (0, 10))
    interval = compare(always(1, events), always(0, events)).interval
    assert interval is not None
    assert (interval.low, interval.high) == (-1, 1)


def test_clusters_are_quarters_not_days() -> None:
    at = datetime(2027, 1, 1, tzinfo=UTC)
    events = [event(i, i % 3 > 0, at=at + timedelta(days=i)) for i in range(270)]
    # 1 January plus 269 days is 27 September: three quarters.
    assert compare(always(0.9, events), always(0.5, events)).clusters == 3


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


def test_differences_that_cancel_do_not_give_certainty() -> None:
    # 7 yes and 3 no: 7 * -0.24 + 3 * 0.56 = 0 in every season. The versions still
    # disagree on every event, so an interval from 0 to 0 would claim too much.
    events = seasons((7, 3), (7, 3), (7, 3))
    result = compare(always(0.9, events), always(0.5, events))
    assert (result.verdict, result.interval) == (Verdict.NOT_ENOUGH_DATA, None)
    assert "exactly the same difference" in (result.no_interval_because or "")


def test_a_tiny_difference_without_spread_is_not_called_none() -> None:
    # 0.1^2 - 0.099^2 = 0.0002 on every event.
    events = seasons((10, 0), (10, 0), (10, 0))
    result = compare(always(0.9, events), always(0.901, events))
    assert (result.verdict, result.interval) == (Verdict.NOT_ENOUGH_DATA, None)


def test_a_version_does_not_differ_from_itself() -> None:
    events = seasons((10, 0), (5, 5), (8, 2))
    # 0.1 + 0.2 is 0.30000000000000004: rounding must not decide a verdict.
    result = compare(always(0.1 + 0.2, events), always(0.3, events))
    assert result.verdict is Verdict.NO_CLEAR_DIFFERENCE
    assert result.interval is not None
    assert (result.interval.low, result.interval.high) == (0, 0)


def jackknife_error(sums: list[float], counts: list[int]) -> float:
    """Another method to check against: leave out one season and see how far the mean moves."""
    total, events, clusters = sum(sums), sum(counts), len(sums)
    without = [(total - s) / (events - n) for s, n in zip(sums, counts, strict=True)]
    return sqrt((clusters - 1) / clusters * sum((m - total / events) ** 2 for m in without))


def test_a_dominating_season_does_not_hide_its_own_uncertainty() -> None:
    # One season holds 300 of 495 events. Without the correction for large clusters
    # the bootstrap would report only 40% of the jackknife's error.
    counts = [300] + [5] * 39
    sums = [300 * 0.3] + [5 * 0.1 * (-1) ** i for i in range(39)]
    expected = jackknife_error(sums, counts)
    assert bootstrap_standard_error(sums, counts, seed=1) == pytest.approx(expected, rel=0.05)


def test_tiny_seasons_do_not_blow_up_the_error() -> None:
    # Always 60% against always 50%: 0.16 - 0.25 = -0.09 on a yes, 0.11 on a no.
    # Three seasons of 150 events, then one German event for each of them.
    counts = [150, 150, 150, 1, 1, 1]
    sums = [-0.09 * yes + 0.11 * (150 - yes) for yes in (120, 115, 110)] + [-0.09, 0.11, 0.11]
    expected = jackknife_error(sums, counts)
    assert bootstrap_standard_error(sums, counts, seed=1) == pytest.approx(expected, rel=0.05)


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


@pytest.mark.parametrize(
    "conflicting",
    [
        event(2, False),
        event(2, country="DE"),
        event(2, at=datetime(2027, 2, 1, 0, 1, tzinfo=UTC)),
    ],
    ids=["result", "country", "time"],
)
def test_two_descriptions_of_one_event_are_refused(conflicting: ReportedEvent) -> None:
    with pytest.raises(ValueError, match="Event 2 has a different result, country or time"):
        compare(always(0.5, [event(1), event(2)]), always(0.5, [event(1), conflicting]))


def test_the_seed_decides_the_redraws() -> None:
    first, second = noisy_versions(Random(6))  # noqa: S311
    assert compare(first, second, seed=1) == compare(first, second, seed=1)
    assert compare(first, second, seed=1) != compare(first, second, seed=2)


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
    [({"US": 10}, 3), ({"US": 100, "DE": 5}, 3)],
    ids=["three small seasons", "six seasons of very unequal size"],
)
def test_interval_holds_the_truth_about_as_often_as_it_claims(
    sizes: dict[str, int], quarters: int
) -> None:
    assert 0.92 <= simulated_coverage(sizes, quarters, repeats=400) <= 0.98


@pytest.mark.parametrize(
    ("degrees", "confidence", "printed"),
    [
        (1, 0.95, 12.706),
        (2, 0.95, 4.303),
        (3, 0.95, 3.182),
        (10, 0.95, 2.228),
        (30, 0.95, 2.042),
        (120, 0.95, 1.980),
        (5, 0.99, 4.032),
        (1, 0.999, 636.619),
        (2, 0.60, 1.061),
        (10, 0.60, 0.879),
    ],
)
def test_t_matches_the_printed_table(degrees: int, confidence: float, printed: float) -> None:
    assert t_critical(degrees, confidence) == pytest.approx(printed, abs=0.0006)


def test_t_for_very_many_seasons_is_the_normal_value() -> None:
    assert t_critical(10**9, 0.95) == pytest.approx(1.960, abs=0.003)
