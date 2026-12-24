"""Which forecasts count and what follows from them, without a database."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from random import Random

import pytest

from stockme.evaluation import Standing, Verdict
from stockme.lab.counting import Call, LeftOut, count_forecasts
from stockme.lab.records import (
    Asked,
    JudgeAnswer,
    KnownResult,
    LockedForecast,
    Records,
    Version,
)
from stockme.lab.summaries import (
    JudgeCost,
    calibrate,
    compare_versions,
    rank_models,
    scoreboard,
)

IFRS = ("ifrs", "EUR")
START = datetime(2027, 2, 1, tzinfo=UTC)
A = Version(1, "A", "1", runs=1, cost_usd=Decimal(1))
B = Version(2, "B", "1", runs=1, cost_usd=Decimal(1))


def eps(estimate: str, measure: tuple[str, ...] = IFRS) -> Asked:
    return Asked(measure, Decimal(estimate))


def result(
    event_id: int, value: str = "2", asked: Asked | None = None, at: datetime = START
) -> KnownResult:
    return KnownResult(event_id, "DE", at, IFRS, Decimal(value), None, asked)


class Locks:
    """Forecasts in the order in which they are added."""

    def __init__(self) -> None:
        self.forecasts: list[LockedForecast] = []

    def add(
        self,
        version: Version,
        event_id: int,
        chance: float = 0.8,
        asked: Asked | None = None,
        in_time: bool = True,
        reported: bool = True,
    ) -> int:
        number = len(self.forecasts) + 1
        self.forecasts.append(
            LockedForecast(
                id=number,
                run_id=number,
                event_id=event_id,
                version=version.key,
                lineup_id=version.lineup_id,
                asked=asked or eps("1"),
                median=chance,
                geometric_mean=chance / 2,
                mean=chance / 4,
                locked_at=START - timedelta(days=30) + timedelta(seconds=number),
                locked_in_time=in_time,
                reported=reported,
            )
        )
        return number

    def records(self, results: Iterable[KnownResult] = ()) -> Records:
        return Records([A, B], self.forecasts, {r.event_id: r for r in results})


@pytest.mark.parametrize(
    ("reported", "beat"), [("1.4501", True), ("1.4500", False), ("1.4499", False)]
)
def test_exactly_the_estimate_is_a_no(reported: str, beat: bool) -> None:
    locks = Locks()
    locks.add(A, 1, asked=eps("1.45"))
    counted = count_forecasts(locks.records([result(1, reported)]))[A.key]
    assert counted.scored[1].event.outcome is beat


@pytest.mark.parametrize(
    ("chance", "reported", "call"),
    [
        (0.500001, "2", Call.RIGHT),
        (0.499999, "2", Call.WRONG),
        (0.500001, "1", Call.WRONG),
        (0.499999, "1", Call.RIGHT),
        (0.5, "2", Call.NO_CALL),
        (0.5, "1", Call.NO_CALL),
    ],
)
def test_the_call_is_right_or_wrong_and_half_is_none(
    chance: float, reported: str, call: Call
) -> None:
    locks = Locks()
    locks.add(A, 1, chance, asked=eps("1"))
    assert count_forecasts(locks.records([result(1, reported)]))[A.key].scored[1].call == call


@pytest.mark.parametrize(
    ("share", "index", "beat"), [("1", "2", False), ("-1", "-2", True), ("1", "1.0", False)]
)
def test_the_share_must_do_better_than_the_index(share: str, index: str, beat: bool) -> None:
    dax = ("DAX",)
    known = KnownResult(1, "DE", START, dax, Decimal(share), Decimal(index), Asked(dax))
    locks = Locks()
    locks.add(A, 1, asked=Asked(dax))
    locks.add(B, 1, asked=Asked(("S&P 500",)))
    counted = count_forecasts(locks.records([known]))
    assert counted[A.key].scored[1].event.outcome is beat
    assert counted[B.key].left_out == {LeftOut.DOES_NOT_MATCH: 1}


def test_every_forecast_is_scored_or_left_out_for_one_reason() -> None:
    locks = Locks()
    locks.add(A, 1, 0.7)
    locks.add(A, 1, 0.9)
    locks.add(A, 2, in_time=False)
    locks.add(A, 2, in_time=False)
    locks.add(A, 3)
    locks.add(A, 6, reported=False)
    locks.add(A, 4, asked=eps("1", ("adjusted", "EUR")))
    locks.add(A, 5, asked=eps("1", ("ifrs", "USD")))
    locks.add(B, 1, 0.6)
    counted = count_forecasts(locks.records([result(n) for n in (1, 2, 4, 5)]))
    own = counted[A.key]
    assert [(i, s.forecast.median) for i, s in own.scored.items()] == [(1, 0.7)]
    assert own.left_out == {
        LeftOut.NOT_FIRST_RUN: 2,
        LeftOut.LOCKED_LATE: 1,
        LeftOut.RESULT_MISSING: 1,
        LeftOut.NOT_REPORTED_YET: 1,
        LeftOut.DOES_NOT_MATCH: 2,
    }
    assert len(own.scored) + own.left_out.total() == 8
    # Another version has its own first run.
    assert counted[B.key].scored[1].forecast.median == 0.6


def test_a_first_forecast_that_cannot_be_scored_is_not_replaced() -> None:
    locks = Locks()
    locks.add(A, 1, asked=eps("1", ("adjusted", "EUR")))
    locks.add(A, 1)
    counted = count_forecasts(locks.records([result(1)]))[A.key]
    assert counted.scored == {}
    assert counted.left_out == {LeftOut.DOES_NOT_MATCH: 1, LeftOut.NOT_FIRST_RUN: 1}


def test_the_scoreboard_by_hand() -> None:
    locks = Locks()
    # Events 1 and 2 follow each other. Event 2 was a yes for the estimate of this
    # version, but would have been a no for the estimate of the event.
    locks.add(A, 2, 0.8, asked=eps("1"))
    day = timedelta(days=1)
    results = [
        result(1, "2", asked=eps("1"), at=START - 3 * day),
        result(2, "2", asked=eps("3"), at=START),
        result(3, "2", asked=None, at=START - 2 * day),  # Had no estimate.
        result(4, "2", asked=eps("1", ("adjusted", "EUR")), at=START - day),  # Does not fit.
        result(5, "2", asked=eps("1"), at=START + day),  # Later, so not known yet.
    ]
    first, second = scoreboard(locks.records(results))
    assert first.mean_brier is not None
    assert first.mean_brier.median == pytest.approx(0.2**2)
    assert first.mean_brier.geometric_mean == pytest.approx(0.6**2)
    assert first.mean_brier.mean == pytest.approx(0.8**2)
    # Half of 10 events, plus one yes: 6 of 11.
    assert first.base_rate is not None
    assert first.base_rate.mean_brier == pytest.approx((1 - 6 / 11) ** 2)
    assert first.base_rate.comparison.shared_events == 1
    assert first.base_rate.comparison.mean_difference == pytest.approx(0.04 - (5 / 11) ** 2)
    # A version without a scored event has no score.
    assert (second.summary.events, second.mean_brier, second.base_rate) == (0, None, None)


def test_the_base_rate_uses_the_estimate_of_the_version_it_is_compared_with() -> None:
    locks = Locks()
    for version, estimate in ((A, "1"), (B, "3")):  # The same result: a yes, then a no.
        locks.add(version, 1, asked=eps(estimate))
        locks.add(version, 2)
    results = [
        result(1, "2", asked=eps("1")),
        result(2, "2", asked=eps("1"), at=START + timedelta(days=1)),
    ]
    first, second = scoreboard(locks.records(results))
    assert first.base_rate is not None and second.base_rate is not None
    assert first.base_rate.mean_brier == pytest.approx((0.5**2 + (1 - 6 / 11) ** 2) / 2)
    assert second.base_rate.mean_brier == pytest.approx((0.5**2 + (1 - 5 / 11) ** 2) / 2)


def many(count: int, seasons: int = 5) -> list[KnownResult]:
    """Half of the results are above an estimate of 1."""
    return [
        result(n, "2" if n % 2 else "0", eps("1"), START + timedelta(days=91 * (n % seasons)))
        for n in range(count)
    ]


def test_a_clearly_better_version_wins() -> None:
    locks = Locks()
    results = many(60)
    for known in results:
        good = 0.7 + known.event_id % 7 / 100
        locks.add(A, known.event_id, good if known.value > 1 else 1 - good)
        locks.add(B, known.event_id, 0.5)
    duel = compare_versions(locks.records(results), A, B)
    assert duel.comparison.verdict == Verdict.FIRST_BETTER
    assert duel.further_results is None
    assert duel.first.events == duel.comparison.shared_events == 60
    turned = compare_versions(locks.records(results), B, A)
    assert turned.comparison.verdict == Verdict.SECOND_BETTER


def test_an_open_comparison_says_how_many_results_are_missing() -> None:
    locks = Locks()
    results = many(60)
    guess = Random(1)  # noqa: S311
    for known in results:
        locks.add(A, known.event_id, 0.5)
        locks.add(B, known.event_id, guess.uniform(0.3, 0.7))
    # Enough events, but no clear difference: an estimate.
    duel = compare_versions(locks.records(results), A, B)
    assert duel.comparison.verdict == Verdict.NO_CLEAR_DIFFERENCE
    assert duel.further_results is not None and duel.further_results.more
    assert duel.further_results.note.startswith("Estimate")
    # Too few events: what is missing at the least.
    few = compare_versions(locks.records(results[:20]), A, B)
    assert few.further_results is not None
    assert few.further_results.more == 10
    # Enough events in too few seasons.
    narrow = compare_versions(locks.records(many(60, seasons=2)), A, B)
    assert narrow.further_results is not None
    assert narrow.further_results.more == 1
    # Nothing at all.
    none = compare_versions(locks.records(), A, B)
    assert none.comparison.no_interval_because == "There are no shared events yet"
    assert none.further_results is not None and none.further_results.more == 30


def test_equal_versions_need_no_plan() -> None:
    locks = Locks()
    results = many(60)
    for known in results:
        locks.add(A, known.event_id, 0.6)
        locks.add(B, known.event_id, 0.6)
    duel = compare_versions(locks.records(results), A, B)
    assert duel.comparison.verdict == Verdict.NO_CLEAR_DIFFERENCE
    assert duel.further_results is not None
    assert duel.further_results.more is None


@pytest.mark.parametrize("value", ["9", "1.2"])  # The same answer for both, or not.
def test_different_estimates_are_different_questions(value: str) -> None:
    locks = Locks()
    for version, estimate in ((A, "1"), (B, "1.5")):
        locks.add(version, 1, asked=eps(estimate))
        locks.add(version, 2, asked=eps("1.0"))
    locks.add(A, 3)
    duel = compare_versions(locks.records([result(n, value) for n in (1, 2, 3)]), A, B)
    assert duel.different_estimates == 1
    assert duel.comparison.shared_events == 1
    assert (duel.first.events, duel.second.events) == (3, 2)


def test_calibration_has_ten_groups_or_none() -> None:
    locks = Locks()
    locks.add(A, 1, 0.85)
    report = calibrate(locks.records([result(1)]), A)
    assert [g.forecasts for g in report.groups] == [0] * 8 + [1, 0]
    assert calibrate(locks.records(), A).groups == []


def test_a_models_first_answer_counts_and_the_lower_seat() -> None:
    locks = Locks()
    late = locks.add(A, 1, in_time=False)
    first = locks.add(A, 2)
    repeated = locks.add(A, 2)
    other = locks.add(B, 2)
    answers = [
        JudgeAnswer(other, "x", 0.2),
        JudgeAnswer(other, "y", 0.4),
        JudgeAnswer(repeated, "x", 0.1),
        JudgeAnswer(first, "x", 0.9),
        JudgeAnswer(first, "x", 0.3),
        JudgeAnswer(late, "x", 0.5),
    ]
    ranking = rank_models(locks.records([result(1), result(2)]), answers, ())
    board = ranking.board
    assert (board.shared_events, board.not_ranked_because is None) == (1, False)
    means = {e.model: (e.forecasts, e.mean_brier) for e in board.entries}
    assert means == {"x": (1, pytest.approx(0.1**2)), "y": (1, pytest.approx(0.6**2))}


def test_the_cost_of_a_model_is_that_of_the_answers_that_count() -> None:
    locks = Locks()
    first, repeated, other = locks.add(A, 1), locks.add(A, 1), locks.add(A, 2)
    unscored = locks.add(A, 3)
    cost = Decimal
    answers = [
        JudgeAnswer(first, "x", 0.5, cost("0.02")),
        JudgeAnswer(first, "x", 0.5, cost("0.50")),  # The upper seat.
        JudgeAnswer(first, "y", 0.5, cost("0.03")),
        JudgeAnswer(first, "z", 0.5, cost(0)),
        JudgeAnswer(repeated, "x", 0.5, cost("0.70")),
        JudgeAnswer(other, "x", 0.5, cost("0.03")),
        JudgeAnswer(other, "y", 0.5, None),
        JudgeAnswer(unscored, "x", 0.5, None),
    ]
    records = locks.records([result(1), result(2)])
    # Free is a price. An unclear one is counted and never guessed.
    costs = rank_models(records, answers, {"x", "y", "z", "never"}).costs
    assert costs == {
        "x": JudgeCost(cost("0.025"), 0),
        "y": JudgeCost(cost("0.03"), 1),
        "z": JudgeCost(cost(0), 0),
        "never": JudgeCost(None, 0),
    }
    # The mean is rounded to as many places as a cost has.
    cheap = [JudgeAnswer(first, "x", 0.5, cost("0.01")), JudgeAnswer(other, "x", 0.5, cost("1E-8"))]
    assert rank_models(records, cheap, ()).costs == {"x": JudgeCost(cost("0.00500000"), 0)}


def test_a_model_answers_by_the_lock_and_not_by_the_version() -> None:
    locks = Locks()
    locks.add(A, 1)
    earlier = locks.add(B, 2)
    later = locks.add(A, 2)
    answers = [JudgeAnswer(1, "x", 1.0), JudgeAnswer(earlier, "x", 0.9)]
    answers.append(JudgeAnswer(later, "x", 0.1))
    ranking = rank_models(locks.records([result(1), result(2)]), answers, ())
    assert ranking.board.entries[0].mean_brier == pytest.approx(0.1**2 / 2)


def test_the_leaderboard_ranks_named_models_and_skips_different_estimates() -> None:
    locks = Locks()
    results = many(62)
    answers = []
    for known in results:
        one = locks.add(A, known.event_id)
        # The last two events were about another estimate. For one of them the
        # answer would even be another.
        changed = {60: "-1", 61: "1.1"}.get(known.event_id, "1")
        two = locks.add(B, known.event_id, asked=eps(changed))
        good = 0.8 + known.event_id % 7 / 100
        answers.append(JudgeAnswer(one, "good", good if known.value > 1 else 1 - good))
        answers.append(JudgeAnswer(two, "bad", 0.5 + known.event_id % 3 / 100))
    answers.append(JudgeAnswer(1, "rare", 0.5))
    records = locks.records(results)

    ranking = rank_models(records, answers, {"good", "bad"})
    assert ranking.different_estimates == 2
    assert ranking.board.shared_events == 60
    assert [(e.model, e.standing, e.forecasts) for e in ranking.board.entries] == [
        ("good", Standing.LEADER, 62),
        ("bad", Standing.BEHIND_LEADER, 62),
    ]
    # One rarely used model leaves a single shared event.
    assert rank_models(records, answers, ()).board.shared_events == 1
    # A name that never judged is listed, with nothing to show.
    unknown = rank_models(records, answers, {"good", "never"}).board
    assert unknown.not_ranked_because == "There are no shared events yet"
    assert [(e.model, e.rank, e.forecasts) for e in unknown.entries] == [
        ("good", None, 62),
        ("never", None, 0),
    ]


def test_only_different_estimates_leave_an_empty_board() -> None:
    locks = Locks()
    answers = [
        JudgeAnswer(locks.add(A, 1), "x", 0.5),
        JudgeAnswer(locks.add(B, 1, asked=eps("1.5")), "y", 0.5),
    ]
    ranking = rank_models(locks.records([result(1)]), answers, ())
    assert ranking.different_estimates == 1
    assert [(e.model, e.forecasts) for e in ranking.board.entries] == [("x", 1), ("y", 1)]
    assert rank_models(locks.records(), [], ()).board.entries == ()
