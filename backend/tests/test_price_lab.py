"""What counts as one independent observation among questions about closes, and the start of
their base rate. The end-to-end tests are in test_price_questions.py."""

import ast
import inspect
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from stockme import questions
from stockme.evaluation import Forecast, ReportedEvent, compare
from stockme.lab.topics import GOES_UP, Topic, period_of
from stockme.models import Horizon, LevelKind, Question
from stockme.questions.terms import SPANS

FEBRUARY = datetime(2027, 2, 26, 21, tzinfo=UTC)


@pytest.mark.parametrize(
    ("horizon", "period"),
    [(Horizon.WEEK, "2027-02"), (Horizon.MONTH, "2027-Q1"), (Horizon.QUARTER, "2027")],
)
def test_a_period_is_longer_than_what_its_questions_look_ahead(
    horizon: Horizon, period: str
) -> None:
    assert period_of(horizon, FEBRUARY) == period
    same = {period_of(horizon, FEBRUARY + timedelta(days=n)) for n in range(400)}
    length = 400 / len(same) / 7 * 5  # In sessions, roughly.
    assert length > 2 * SPANS[horizon].usual


def closed(number: int, day: datetime, country: str = "US") -> ReportedEvent:
    return ReportedEvent(
        number, country, day, number % 3 > 0, day - timedelta(days=7), period_of(Horizon.WEEK, day)
    )


def test_many_questions_of_one_month_are_still_one_observation() -> None:
    """Whatever the share and the country, so no verdict comes from a single lucky month."""
    month = [
        closed(n, FEBRUARY - timedelta(days=n % 20), "US" if n % 2 else "DE") for n in range(90)
    ]
    good = [Forecast(e, 0.9 if e.outcome else 0.1) for e in month]
    bad = [Forecast(e, 0.1 if e.outcome else 0.9) for e in month]
    verdict = compare(good, bad)
    assert (verdict.clusters, verdict.verdict) == (1, "not_enough_data")
    assert verdict.no_interval_because == (
        "Separate periods with shared questions: 1. At least 3 are needed"
    )


def test_the_base_rate_expects_more_yes_the_longer_it_takes() -> None:
    def prior_of(horizon: Horizon, level: LevelKind) -> float | None:
        prior = Topic(Question.CLOSES_ABOVE, horizon, level).prior
        return prior.share if prior else None

    shares = [prior_of(horizon, LevelKind.LAST_CLOSE) for horizon in Horizon]
    assert shares == [0.52, 0.54, 0.57]
    assert {prior.events for prior in GOES_UP.values()} == {100}
    assert {prior_of(horizon, LevelKind.CHOSEN) for horizon in Horizon} == {None}


def test_a_question_needs_times_with_a_time_zone() -> None:
    with pytest.raises(ValueError, match="time zone"):
        replace(closed(1, FEBRUARY), asked_at=datetime(2027, 2, 1))  # noqa: DTZ001


def test_the_questions_do_not_know_of_markets() -> None:
    """Prompts use this package, so nothing in it may lead to a price of Polymarket."""
    for path in Path(inspect.getfile(questions)).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import | ast.ImportFrom):
                names = [getattr(node, "module", None) or "", *(a.name for a in node.names)]
                assert "markets" not in " ".join(names), path
