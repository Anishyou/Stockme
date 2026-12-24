"""A version in the Lab beside the base rate, Polymarket and one model alone."""

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from random import Random

import pytest

from stockme.evaluation import Verdict
from stockme.lab.beside import Beside, NoAnswer, Reason, Who, set_beside, why
from stockme.lab.market import NoPrice
from stockme.lab.reading import compared_runs
from stockme.lab.records import Asked, KnownResult, LockedForecast, Records, Version
from stockme.lab.summaries import compare_versions, scoreboard
from stockme.markets import MarketPrice, MarketStatus
from stockme.models import Question
from stockme.questions.price_only import NoChance

ASKED = Asked(("gaap", "USD"), Decimal(1))
TEAM = Version(1, "Team", "1", runs=1, cost_usd=Decimal(1))
ALONE = Version(2, "Alone", "1", runs=1, cost_usd=Decimal(1), one_model="a:b")
OTHER = Version(3, "Other", "1", runs=1, cost_usd=Decimal(1), one_model="a:c")
FAKE = Version(4, "Fake", "1", runs=1, cost_usd=Decimal(0), one_model="fake:x", made_up=True)


def reported(event_id: int) -> datetime:
    """Ten in each quarter."""
    return datetime(2026, 1, 15, tzinfo=UTC) + timedelta(days=91 * ((event_id - 1) // 10))


def locked(version: Version, event_id: int, median: float) -> LockedForecast:
    number = 1000 * version.lineup_id + event_id
    return LockedForecast(
        id=number,
        run_id=number,
        event_id=event_id,
        version=version.key,
        lineup_id=version.lineup_id,
        asked=ASKED,
        median=median,
        geometric_mean=median,
        mean=median,
        locked_at=reported(event_id) - timedelta(days=1),
        locked_in_time=True,
        reported=True,
        read="the same",
    )


def market(price: str, status: str = "saved", volume: int = 5000) -> MarketPrice:
    if status != "saved":
        return MarketPrice(status=status)
    chance = Decimal(price)
    return MarketPrice(
        status=status,
        price=chance,
        bid=chance,
        ask=chance,
        volume=Decimal(volume),
        liquidity=Decimal(5000),
    )


def results(outcomes: Mapping[int, bool]) -> dict[int, KnownResult]:
    return {
        n: KnownResult(
            *(n, "US", reported(n), ASKED.measure, Decimal(2 if yes else 0), None, ASKED)
        )
        for n, yes in outcomes.items()
    }


def beside(
    records: Records, prices: Mapping[int, MarketPrice], version: Version = TEAM
) -> list[Beside]:
    """The prices are given by event."""
    by_forecast = {1000 * version.lineup_id + event_id: p for event_id, p in prices.items()}
    summary, found = set_beside(records, Question.EPS_BEAT, version, by_forecast)
    for one in found:
        assert one.comparison.shared_events + one.left_out.total() == summary.events
    return list(found)


def test_each_pair_is_scored_on_its_own_shared_events() -> None:
    """Worked out by hand. The answers are yes, no, yes, yes."""
    forecasts = [
        *(locked(TEAM, n, p) for n, p in ((1, 0.8), (2, 0.4), (3, 0.6), (4, 0.7))),
        locked(ALONE, 1, 0.9),
        locked(ALONE, 2, 0.9),
        replace(locked(ALONE, 3, 0.9), asked=Asked(("gaap", "USD"), Decimal("1.1"))),
        locked(ALONE, 5, 0.1),  # Which the team has never forecast.
    ]
    records = Records(
        [TEAM, ALONE], forecasts, results({1: True, 2: False, 3: True, 4: True, 5: True})
    )
    prices = {
        1: market("0.7"),
        2: market("0.1", volume=999),  # Good, and still not counted.
        3: market("0.5"),
        4: market("", "no_market"),
    }
    base, polymarket, alone = beside(records, prices)

    assert (base.who, base.comparison.shared_events) == (Who.BASE_RATE, 4)
    assert (polymarket.who, polymarket.comparison.shared_events) == (Who.POLYMARKET, 2)
    assert polymarket.left_out == {NoPrice.THIN: 1, NoPrice.NO_MARKET: 1}
    assert polymarket.mean_errors is not None
    # Questions 1 and 3: the team 0.04 and 0.16, the market 0.09 and 0.25.
    assert polymarket.mean_errors.version == pytest.approx(0.10)
    assert polymarket.mean_errors.other == pytest.approx(0.17)
    assert polymarket.comparison.mean_difference == pytest.approx(-0.07)

    assert (alone.who, alone.other and alone.other.version) == (Who.ONE_MODEL, ALONE)
    assert alone.left_out == {NoAnswer.NO_FORECAST: 1, NoAnswer.DIFFERENT_ESTIMATES: 1}
    assert alone.mean_errors is not None
    # Questions 1 and 2: the team 0.04 and 0.16, the model 0.01 and 0.81.
    assert alone.mean_errors.version == pytest.approx(0.10)
    assert alone.mean_errors.other == pytest.approx(0.41)

    # Two results are no verdict.
    for one in (base, polymarket, alone):
        assert (one.comparison.verdict, one.comparison.interval) == ("not_enough_data", None)
        assert one.further_results is not None


def test_one_model_that_could_know_more_or_less_is_left_out() -> None:
    """Whoever was first. It would flatter one of the two."""
    forecasts = [
        *(locked(TEAM, n, 0.8) for n in range(1, 5)),
        locked(ALONE, 1, 0.9),
        replace(locked(ALONE, 2, 0.5), bells=1),
        replace(locked(ALONE, 3, 0.5), read="less"),
        # Both at once is one reason, the one that a page gives as well.
        replace(locked(ALONE, 4, 0.5), read="less", bells=1),
    ]
    known = results(dict.fromkeys(range(1, 5), True))
    for version, other in ((TEAM, ALONE), (ALONE, replace(TEAM, one_model="a:d"))):
        *_, alone = beside(Records([other, version], forecasts, known), {}, version)
        assert alone.other is not None
        assert (alone.other.events, alone.comparison.shared_events) == (4, 1)
        assert alone.left_out == {
            NoAnswer.DIFFERENT_SESSIONS: 2,
            NoAnswer.DIFFERENT_DOCUMENTS: 1,
        }
        assert alone.mean_errors is not None
        errors = [alone.mean_errors.version, alone.mean_errors.other]
        assert sorted(errors) == pytest.approx([0.01, 0.04])


def test_only_what_is_compared_is_read_again() -> None:
    """The documents of a run can have hundreds of thousands of letters."""
    asked = Asked(("gaap", "USD"), Decimal("1.1"))
    forecasts = [
        *(locked(TEAM, n, 0.8) for n in range(1, 7)),
        locked(ALONE, 1, 0.9),
        replace(locked(ALONE, 1, 0.9), id=1, run_id=1),  # Repeated.
        replace(locked(ALONE, 2, 0.9), asked=asked),
        replace(locked(ALONE, 3, 0.9), bells=1),
        replace(locked(ALONE, 4, 0.9), locked_in_time=False),
        locked(ALONE, 6, 0.9),  # Without a result.
        locked(OTHER, 5, 0.9),
    ]
    records = Records([OTHER, ALONE, TEAM], forecasts, results(dict.fromkeys(range(1, 6), True)))
    assert compared_runs(records, TEAM.key, [ALONE.key]) == {1001, 2001}
    assert compared_runs(records, TEAM.key, [ALONE.key, OTHER.key]) == {1001, 2001, 1005, 3005}
    assert compared_runs(records, ALONE.key, [OTHER.key]) == set()


def test_the_older_comparison_leaves_out_what_only_a_team_or_a_model_read() -> None:
    forecasts = [locked(version, n, 0.8) for version in (TEAM, ALONE, OTHER) for n in (1, 2, 3)]
    forecasts = [
        replace(f, read="more") if f.version != TEAM.key and f.event_id == 2 else f
        for f in forecasts
    ]
    known = results(dict.fromkeys((1, 2, 3), True))
    records = Records([OTHER, ALONE, TEAM], forecasts, known)
    for pair in ((TEAM, ALONE), (OTHER, TEAM)):
        duel = compare_versions(records, *pair)
        assert (duel.comparison.shared_events, duel.different_documents) == (2, 1)
        assert (duel.first.events, duel.second.events) == (3, 3)
    # A new lineup is no new model, on the events that it has answered before.
    twin = replace(OTHER, lineup_id=5)
    earlier = [replace(locked(twin, n, 0.1), one_model="a:c") for n in (1, 2)]
    alone = [replace(f, one_model="a:c") if f.version == OTHER.key else f for f in forecasts]
    records = Records([twin, OTHER, ALONE, TEAM], [*earlier, *alone], known)
    duel = compare_versions(records, TEAM, OTHER)
    assert (duel.comparison.shared_events, duel.answered_before, duel.different_documents) == (
        *(1, 2, 0),
    )
    [line] = [
        line for line in beside(records, {}) if line.other and line.other.version.key == OTHER.key
    ]
    assert line.left_out == {NoAnswer.ANSWERED_BEFORE: 2}
    assert compared_runs(records, TEAM.key, [OTHER.key]) == {1003, 3003}
    records = Records([OTHER, ALONE, TEAM], forecasts, known)
    # Two teams or two models alone are compared as before.
    twice = replace(OTHER, one_model=None)
    for pair in ((TEAM, twice), (ALONE, OTHER)):
        duel = compare_versions(records, *pair)
        assert (duel.comparison.shared_events, duel.different_documents) == (3, None)


def test_who_stands_beside_whom() -> None:
    forecasts = [locked(version, 1, 0.6) for version in (TEAM, ALONE, OTHER, FAKE)]
    records = Records([FAKE, OTHER, ALONE, TEAM], forecasts, results({1: True}))

    def models(version: Version) -> list[str | None]:
        return [one.other.version.one_model for one in beside(records, {}, version) if one.other]

    # Nobody beside itself, and nothing made up beside a real one.
    assert models(TEAM) == ["a:c", "a:b"]
    assert models(ALONE) == ["a:c"]
    assert models(FAKE) == ["a:c", "a:b"]


def test_without_a_result_there_is_an_empty_answer() -> None:
    records = Records([ALONE, TEAM], [locked(TEAM, 1, 0.6)], {})
    for one in beside(records, {}):
        assert (one.mean_errors, one.comparison.shared_events) == (None, 0)
        assert one.comparison.no_interval_because == "There are no shared events yet"
    # The index has no market at all, and says so instead of looking like a gap.
    known = replace(results({1: True})[1], index_change=Decimal(0))
    records = Records([TEAM], [locked(TEAM, 1, 0.6)], {1: known})
    _, found = set_beside(records, Question.BEATS_INDEX, TEAM, {})
    assert found[1].left_out == {NoPrice.NEVER_ASKED_THERE: 1}


@pytest.mark.parametrize(
    ("market_knows", "verdict"),
    [(0.3, Verdict.SECOND_BETTER), (-0.3, Verdict.FIRST_BETTER), (0.0, None)],
)
def test_enough_results_give_a_verdict_with_the_maths_of_003(
    market_knows: float, verdict: Verdict | None
) -> None:
    luck = Random(1)  # noqa: S311  (repeatable on purpose)
    outcomes = {n: luck.random() < 0.6 for n in range(1, 121)}

    def chance(yes: bool, knows: float) -> float:
        return 0.5 + (knows if yes else -knows) + luck.uniform(-0.1, 0.1)

    forecasts = [locked(TEAM, n, chance(yes, 0.0)) for n, yes in outcomes.items()]
    prices = {n: market(f"{chance(yes, market_knows):.4f}") for n, yes in outcomes.items()}
    records = Records([TEAM], forecasts, results(outcomes))
    base, polymarket = beside(records, prices)
    # The first box and the list of all versions say the same about this version.
    [row] = scoreboard(records)
    assert row.base_rate is not None
    assert row.base_rate.comparison == base.comparison
    assert polymarket.comparison.clusters == 12
    assert polymarket.comparison.interval is not None
    if verdict:
        assert polymarket.comparison.verdict is verdict
        assert polymarket.further_results is None


def test_every_reason_has_its_words() -> None:
    reasons: list[Reason] = [*NoChance, *NoPrice, *NoAnswer]
    said = [why(question, reason) for question in Question for reason in reasons]
    # A share price has no quarters.
    uncovered = [why(question, NoPrice.NOT_COVERED) for question in Question]
    assert ["single quarters" in text for text in uncovered] == [
        question is not Question.CLOSES_ABOVE for question in Question
    ]
    # Each reason of the table is one here, or a price would be missing without a word.
    assert {s.value for s in MarketStatus} - {"saved"} <= {r.value for r in NoPrice}
    assert not [text for text in said if "\u2014" in text or text.endswith(".")]
