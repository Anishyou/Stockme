"""What counts as one independent observation among questions about closes, and which forecasts
are compared. The end-to-end tests are in test_price_questions.py."""

import ast
import inspect
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from stockme import questions
from stockme.evaluation import Forecast, ReportedEvent, compare
from stockme.lab.records import (
    Asked,
    JudgeAnswer,
    KnownResult,
    LockedForecast,
    Records,
    Version,
)
from stockme.lab.summaries import compare_versions, rank_models
from stockme.lab.topics import period_of
from stockme.models import Horizon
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
    return ReportedEvent(number, country, day, number % 3 > 0, period_of(Horizon.WEEK, day))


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


PRICE = ("USD",)
FIRST = Version(1, "A", "p1", runs=1, cost_usd=Decimal(1))
SECOND = Version(2, "B", "p1", runs=1, cost_usd=Decimal(1))


def locked(number: int, version: Version, event_id: int, bells: int) -> LockedForecast:
    return LockedForecast(
        id=number,
        run_id=number,
        event_id=event_id,
        version=version.key,
        lineup_id=version.lineup_id,
        asked=Asked(PRICE, Decimal(100)),
        median=0.6,
        geometric_mean=0.6,
        mean=0.6,
        locked_at=FEBRUARY - timedelta(days=9) + timedelta(seconds=number),
        locked_in_time=True,
        reported=True,
        bells=bells,
    )


def test_only_forecasts_that_could_know_the_same_are_compared() -> None:
    """Question 1 locked twice before the same opening. In question 2, one of them locked after
    it, and in question 3 a whole session later."""
    bells = {1: (0, 0), 2: (0, 1), 3: (2, 4)}
    forecasts = [
        locked(2 * event_id + n, version, event_id, both[n])
        for event_id, both in bells.items()
        for n, version in enumerate((FIRST, SECOND))
    ]
    results = {
        n: KnownResult(n, "US", FEBRUARY, PRICE, Decimal(101), None, None, "2027-02") for n in bells
    }
    records = Records([FIRST, SECOND], forecasts, results)
    duel = compare_versions(records, FIRST, SECOND)
    assert (duel.comparison.shared_events, duel.different_sessions) == (1, 2)
    assert duel.different_estimates == 0
    assert (duel.first.events, duel.second.events) == (3, 3)  # They still have their scores.

    answers = [JudgeAnswer(f.id, f"m{f.lineup_id}", 0.6) for f in forecasts]
    ranking = rank_models(records, answers, ())
    assert (ranking.board.shared_events, ranking.different_sessions) == (1, 2)
    del results[1]
    ranking = rank_models(records, answers, ())
    assert (ranking.board.shared_events, ranking.different_sessions) == (0, 2)


def test_the_questions_do_not_know_of_markets() -> None:
    """Prompts use this package, so nothing in it may lead to a price of Polymarket."""
    for path in Path(inspect.getfile(questions)).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import | ast.ImportFrom):
                names = [getattr(node, "module", None) or "", *(a.name for a in node.names)]
                assert "markets" not in " ".join(names), path
