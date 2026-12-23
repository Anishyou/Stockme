from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from random import Random
from typing import Any

import pytest
from samples import always, event

from stockme.evaluation import (
    Forecast,
    ReportedEvent,
    VersionScore,
    brier_score,
    calibration,
    version_score,
)


def test_brier_score() -> None:
    # (0.7 - 1)^2 = 0.09 and (0.7 - 0)^2 = 0.49
    assert brier_score(0.7, True) == pytest.approx(0.09)
    assert brier_score(0.7, False) == pytest.approx(0.49)
    assert [brier_score(1, True), brier_score(0, False)] == [0, 0]
    assert [brier_score(0, True), brier_score(1, False)] == [1, 1]


BAD_PROBABILITIES = [-0.01, 1.01, float("nan"), float("inf"), True, None, "0.5", Decimal("0.5")]


@pytest.mark.parametrize("bad", BAD_PROBABILITIES)
def test_bad_probability_is_refused(bad: Any) -> None:
    with pytest.raises(ValueError, match="A probability must be"):
        brier_score(bad, True)
    with pytest.raises(ValueError, match="A probability must be"):
        Forecast(event(1), bad)


def test_event_without_a_result_or_time_zone_is_refused() -> None:
    unknown: Any = None
    with pytest.raises(ValueError, match="Event 7 needs a result"):
        ReportedEvent(7, "US", datetime(2027, 2, 1, tzinfo=UTC), unknown)
    with pytest.raises(ValueError, match="A result must be True or False"):
        brier_score(0.5, unknown)
    with pytest.raises(ValueError, match="Event 7 needs a report time with a time zone"):
        ReportedEvent(7, "US", datetime(2027, 2, 1), True)  # noqa: DTZ001


def test_cluster_is_the_country_and_quarter_of_the_report() -> None:
    new_york = timezone(timedelta(hours=-4))
    late_march = datetime(2027, 3, 31, 19, 59, tzinfo=new_york)
    assert event(1, at=late_march).cluster == "US 2027-Q1"
    # One minute later it is already April in UTC.
    assert event(1, at=late_march + timedelta(minutes=1)).cluster == "US 2027-Q2"
    assert event(1, country="DE", at=datetime(2027, 12, 31, tzinfo=UTC)).cluster == "DE 2027-Q4"


def test_version_score() -> None:
    # 0.9 and yes: 0.01. 0.6 and no: 0.36. 0.2 and no: 0.04. Sum 0.41, mean 0.41 / 3.
    forecasts = [
        Forecast(event(1, True), 0.9),
        Forecast(event(2, False), 0.6),
        Forecast(event(3, False), 0.2),
    ]
    assert version_score(forecasts) == VersionScore(pytest.approx(0.41 / 3), events=3)


def test_calibration_counts_a_border_in_the_group_above() -> None:
    # 0 and 0.05 fall in 0-0.1, exactly 0.1 in 0.1-0.2, exactly 0.3 and 0.7 in the
    # groups that start there, 0.0999 stays below 0.1, and 1 joins 0.95 at the top.
    chosen = [0, 0.05, 0.0999, 0.1, 0.3, 0.7, 0.95, 1]
    outcomes = [False, True, False, True, True, False, True, True]
    groups = calibration(
        Forecast(event(i, y), p) for i, (p, y) in enumerate(zip(chosen, outcomes, strict=True))
    )
    assert [g.forecasts for g in groups] == [3, 1, 0, 1, 0, 0, 0, 1, 0, 2]
    assert [(g.low, g.high) for g in groups][::9] == [(0, 0.1), (0.9, 1)]
    # Lowest group: (0 + 0.05 + 0.0999) / 3 = 0.04997, one yes of three.
    assert groups[0].mean_forecast == pytest.approx(0.1499 / 3)
    assert groups[0].share_of_yes == pytest.approx(1 / 3)
    # Highest group: (0.95 + 1) / 2 = 0.975, both yes.
    assert (groups[9].mean_forecast, groups[9].share_of_yes) == (pytest.approx(0.975), 1)
    # An empty group has no share of yes. Zero would look like a finding.
    assert (groups[2].mean_forecast, groups[2].share_of_yes) == (None, None)


@pytest.mark.parametrize("tenth", range(10))
def test_every_border_starts_its_own_group(tenth: int) -> None:
    groups = calibration(always(tenth / 10, [event(1)]))
    assert [g.forecasts for g in groups].index(1) == tenth


@pytest.mark.parametrize("function", [version_score, calibration])
def test_empty_and_repeated_input_is_refused(function: Any) -> None:
    with pytest.raises(ValueError, match="no forecasts to score"):
        function([])
    with pytest.raises(ValueError, match="more than one forecast for event 5"):
        function(always(0.5, [event(5), event(6), event(5)]))


@pytest.mark.parametrize("function", [version_score, calibration])
def test_input_order_does_not_matter(function: Any) -> None:
    rng = Random(1)  # noqa: S311
    forecasts = [Forecast(event(i, rng.random() < 0.6), rng.random()) for i in range(200)]
    expected = function(forecasts)
    for _ in range(20):
        rng.shuffle(forecasts)
        assert function(forecasts) == expected
