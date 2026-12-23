import math
from decimal import Decimal as D

import pytest

from stockme.forecasting.combine import combine, reconcile


@pytest.mark.parametrize(
    ("yes", "no", "chance"),
    [
        ("0.7", "0.3", "0.7"),
        ("0.9", "0.3", "0.8"),  # Leans towards yes: the two add up to more than 1.
        ("0.8", "0.8", "0.5"),
        ("1", "0", "0.99"),
        ("0", "1", "0.01"),
    ],
)
def test_two_answers_become_one_chance(yes: str, no: str, chance: str) -> None:
    assert reconcile(D(yes), D(no)) == D(chance)


def test_the_median_ignores_one_wild_judge_and_the_means_do_not() -> None:
    result = combine([D("0.6"), D("0.62"), D("0.01")])
    assert result.median == D("0.6")
    assert result.mean == D("0.41")
    odds = [0.6 / 0.4, 0.62 / 0.38, 0.01 / 0.99]
    mean_odds = math.prod(odds) ** (1 / 3)
    assert float(result.geometric_mean) == pytest.approx(mean_odds / (1 + mean_odds), abs=1e-6)


def test_an_even_panel_takes_the_middle_of_the_middle() -> None:
    assert combine([D("0.1"), D("0.4"), D("0.5"), D("0.9")]).median == D("0.45")


def test_opposite_judges_cancel_out() -> None:
    result = combine([D("0.01"), D("0.99")])
    assert result.median == result.geometric_mean == result.mean == D("0.5")


def test_one_judge_is_a_panel_too() -> None:
    result = combine([D("0.7")])
    assert result.median == result.geometric_mean == result.mean == D("0.7")
