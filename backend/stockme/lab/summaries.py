"""The answers of the Lab. Pure calculation that takes a while, so run it in a thread."""

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from stockme.evaluation import (
    CalibrationGroup,
    Comparison,
    Forecast,
    Leaderboard,
    LeaderboardEntry,
    ReportedEvent,
    Standing,
    Verdict,
    base_rate,
    calibration,
    leaderboard,
    results_needed,
    version_score,
)
from stockme.evaluation.comparison import (
    DEFAULT_SEED,
    MIN_CLUSTERS,
    MIN_EVENTS,
    compare_on,
    too_little_data,
)
from stockme.evaluation.events import ForecastsByEvent, shared_events
from stockme.lab.counting import (
    Counted,
    LeftOut,
    Scored,
    answered_before,
    count_forecasts,
    reported_event,
)
from stockme.lab.reading import read_the_same
from stockme.lab.records import JudgeAnswer, KnownResult, Prices, Records, Version
from stockme.questions.calendar import EXCHANGES
from stockme.questions.price_only import NoChance, PriceHistory

SMALLEST_COST = Decimal("0.00000001")  # As the calls store it.
SMALLEST_DIFFERENCE = 1e-6  # The least that `results_needed` plans for.


@dataclass(frozen=True, slots=True)
class VersionSummary:
    """`events` were scored. Together with `left_out` they are all forecasts of the version."""

    version: Version
    events: int
    left_out: Counter[LeftOut]


@dataclass(frozen=True, slots=True)
class MeanBrier:
    median: float  # The one that counts.
    geometric_mean: float
    mean: float


@dataclass(frozen=True, slots=True)
class AgainstBaseRate:
    """The version comes first in the comparison, so below zero it beats the base rate. For
    closes_above, the price-only forecast takes the place of the base rate."""

    mean_brier: float
    comparison: Comparison


@dataclass(frozen=True, slots=True)
class ScoreboardRow:
    """Without a scored event there is no score, rather than a misleading 0. For closes_above,
    `without_base_rate` counts the scored events that have no price-only forecast."""

    summary: VersionSummary
    mean_brier: MeanBrier | None
    base_rate: AgainstBaseRate | None
    without_base_rate: Counter[NoChance] = field(default_factory=Counter)


@dataclass(frozen=True, slots=True)
class FurtherResults:
    """`more` is an estimate or a minimum, as the note says. Empty if there is no telling."""

    more: int | None
    note: str


@dataclass(frozen=True, slots=True)
class Duel:
    first: VersionSummary
    second: VersionSummary
    different_estimates: int
    different_sessions: int
    # Only between a team and one model alone, or a new version and the team that it was made from.
    # See docs/specs/034-comparison.md and 045-test-an-idea.md.
    answered_before: int | None
    different_documents: int | None
    before_saved: int | None  # Only for a new version and the team that it was made from.
    comparison: Comparison
    further_results: FurtherResults | None


@dataclass(frozen=True, slots=True)
class CalibrationReport:
    """Without a scored event there are no groups."""

    summary: VersionSummary
    groups: Sequence[CalibrationGroup]


@dataclass(frozen=True, slots=True)
class JudgeCost:
    """The mean over the answers whose cost is known, and how many it leaves out."""

    per_event: Decimal | None
    unclear: int


@dataclass(frozen=True, slots=True)
class ModelRanking:
    """`costs` has one entry for each model on the board."""

    different_estimates: int
    different_sessions: int
    board: Leaderboard
    costs: Mapping[str, JudgeCost]


def scoreboard(records: Records) -> list[ScoreboardRow]:
    counted = count_forecasts(records)
    against = to_beat(records)
    return [
        _row(version, counted.get(version.key, Counted()), against) for version in records.versions
    ]


class Opponent(Protocol):
    def forecasts(self, own: Counted) -> tuple[ForecastsByEvent, Counter[NoChance]]:
        """Its answers to what this version was asked, and for how many it has none."""


def to_beat(records: Records) -> Opponent:
    """The base rate. For closes_above, the price-only forecast, if its prices were loaded."""
    return _BaseRate(records) if records.prices is None else _PriceOnly(records.prices)


class _BaseRate:
    def __init__(self, records: Records) -> None:
        self._usual = _events_as_first_recorded(records.results.values())

    def forecasts(self, own: Counted) -> tuple[ForecastsByEvent, Counter[NoChance]]:
        # The base rate answers the same questions as this version, so for the events
        # that it forecast, its own estimates decide what was a yes.
        events = {**self._usual, **{event_id: s.event for event_id, s in own.scored.items()}}
        return {f.event.id: f for f in base_rate(events.values()) if f.event.id in own.scored}, (
            Counter()
        )


class _PriceOnly:
    def __init__(self, prices: Prices) -> None:
        self._questions = prices.questions
        self._histories = {
            company_id: PriceHistory(EXCHANGES[country], prices.closes.get(company_id, {}))
            for company_id, country in prices.countries.items()
        }

    def forecasts(self, own: Counted) -> tuple[ForecastsByEvent, Counter[NoChance]]:
        found, without = {}, Counter[NoChance]()
        for event_id, scored in own.scored.items():
            question = self._questions[event_id]
            history = self._histories[question.company_id]
            chance = history.chance(question, scored.forecast.locked_at)
            if isinstance(chance, NoChance):
                without[chance] += 1
            else:
                found[event_id] = Forecast(scored.event, chance)
        return found, without


def _row(version: Version, own: Counted, against: Opponent) -> ScoreboardRow:
    summary = VersionSummary(version, len(own.scored), own.left_out)
    if not own.scored:
        return ScoreboardRow(summary, None, None)
    medians = own.medians
    opponent, without = against.forecasts(own)
    return ScoreboardRow(
        summary,
        MeanBrier(
            median=version_score(medians.values()).mean_brier,
            geometric_mean=version_score(
                Forecast(s.event, s.forecast.geometric_mean) for s in own.scored.values()
            ).mean_brier,
            mean=version_score(
                Forecast(s.event, s.forecast.mean) for s in own.scored.values()
            ).mean_brier,
        ),
        AgainstBaseRate(
            mean_brier=version_score(opponent.values()).mean_brier,
            comparison=compare_shared(medians, opponent),
        )
        if opponent
        else None,
        without,
    )


def is_team_against_model(first: Version, second: Version) -> bool:
    return (first.one_model is None) != (second.one_model is None)


def trial_begins(first: Version, second: Version) -> datetime | None:
    """When the newer one was saved, if it was made from the other one, in one step or more. What was
    answered before can have led to its instruction."""
    for new, old in ((first, second), (second, first)):
        if new.made_from and old.lineup_id in new.made_from.ancestors:
            return new.made_from.saved_at
    return None


def needs_readings(first: Version, second: Version) -> bool:
    """Of these two, only answers from the same documents are compared."""
    return is_team_against_model(first, second) or trial_begins(first, second) is not None


def compare_versions(records: Records, first: Version, second: Version) -> Duel:
    """If the two need it, the records have to say what was read."""
    saved_at = trial_begins(first, second)
    counted = count_forecasts(records)
    one = counted.get(first.key, Counted())
    two = counted.get(second.key, Counted())
    early = {
        event_id
        for event_id in one.scored.keys() & two.scored.keys()
        if saved_at is not None
        and min(own.scored[event_id].forecast.locked_at for own in (one, two)) <= saved_at
    }
    # Different estimates are different questions, even when both have the same answer.
    different = {
        event_id
        for event_id in (one.scored.keys() & two.scored.keys()) - early
        if one.scored[event_id].forecast.asked != two.scored[event_id].forecast.asked
    }
    repeated = set()
    if fair := needs_readings(first, second):
        again = answered_before(records.forecasts)
        repeated = {
            event_id
            for event_id in (one.scored.keys() & two.scored.keys()) - early - different
            if again & {one.scored[event_id].forecast.id, two.scored[event_id].forecast.id}
        }
    # Whoever locked later knew more, and that is no skill.
    later = {
        event_id
        for event_id in (one.scored.keys() & two.scored.keys()) - early - different - repeated
        if one.scored[event_id].forecast.bells != two.scored[event_id].forecast.bells
    }
    unequal = early | different | repeated | later
    otherwise_read = set()
    if fair:
        otherwise_read = {
            event_id
            for event_id in (one.scored.keys() & two.scored.keys()) - unequal
            if not read_the_same(one.scored[event_id].forecast, two.scored[event_id].forecast)
        }
        unequal |= otherwise_read
    comparison = compare_shared(_without(one.medians, unequal), _without(two.medians, unequal))
    return Duel(
        first=VersionSummary(first, len(one.scored), one.left_out),
        second=VersionSummary(second, len(two.scored), two.left_out),
        different_estimates=len(different),
        different_sessions=len(later),
        answered_before=len(repeated) if fair else None,
        different_documents=len(otherwise_read) if fair else None,
        before_saved=None if saved_at is None else len(early),
        comparison=comparison,
        further_results=further_results_for(comparison),
    )


def calibrate(records: Records, version: Version) -> CalibrationReport:
    own = count_forecasts(records).get(version.key, Counted())
    return CalibrationReport(
        summary=VersionSummary(version, len(own.scored), own.left_out),
        groups=calibration(own.medians.values()) if own.scored else [],
    )


def rank_models(
    records: Records, answers: Sequence[JudgeAnswer], models: Collection[str]
) -> ModelRanking:
    """All models that judged a scored event, or only the ones named."""
    said: dict[str, dict[int, tuple[Scored, Forecast, Decimal | None]]]
    said = {name: {} for name in models}
    for scored, answer in _in_order(records, answers):
        if models and answer.model not in models:
            continue
        # The first answer of a model counts. Later ones are repetitions.
        said.setdefault(answer.model, {}).setdefault(
            scored.event.id,
            (scored, Forecast(scored.event, answer.probability), answer.cost_usd),
        )
    costs = {name: _mean_cost([cost for _, _, cost in own.values()]) for name, own in said.items()}

    shared = set.intersection(*(set(own) for own in said.values())) if said else set()
    different = {
        event_id
        for event_id in shared
        if len({own[event_id][0].forecast.asked for own in said.values()}) > 1
    }
    later = {
        event_id
        for event_id in shared - different
        if len({own[event_id][0].forecast.bells for own in said.values()}) > 1
    }
    unequal = different | later
    if shared == unequal:
        return ModelRanking(len(different), len(later), _board_without_events(said), costs)
    board = leaderboard(
        {
            name: [
                forecast for event_id, (_, forecast, _) in own.items() if event_id not in unequal
            ]
            for name, own in said.items()
        }
    )
    # The board only saw the events that it could use.
    entries = tuple(replace(e, forecasts=len(said[e.model])) for e in board.entries)
    return ModelRanking(len(different), len(later), replace(board, entries=entries), costs)


def _mean_cost(costs: Sequence[Decimal | None]) -> JudgeCost:
    known = [cost for cost in costs if cost is not None]
    mean = (sum(known, Decimal(0)) / len(known)).quantize(SMALLEST_COST) if known else None
    return JudgeCost(mean, len(costs) - len(known))


def _in_order(
    records: Records, answers: Sequence[JudgeAnswer]
) -> Iterator[tuple[Scored, JudgeAnswer]]:
    """The answers behind scored forecasts, first locked first, by position in the panel."""
    panels: defaultdict[int, list[JudgeAnswer]] = defaultdict(list)
    for answer in answers:
        panels[answer.forecast_id].append(answer)
    scored = [s for counted in count_forecasts(records).values() for s in counted.scored.values()]
    for one in sorted(scored, key=lambda s: (s.forecast.locked_at, s.forecast.id)):
        for answer in panels[one.forecast.id]:
            yield one, answer


def _board_without_events(said: Mapping[str, Collection[int]]) -> Leaderboard:
    """The scoring maths refuses empty input, but here it is an ordinary beginning."""
    return Leaderboard(
        shared_events=0,
        clusters=0,
        not_ranked_because=too_little_data(0, 0),
        entries=tuple(
            LeaderboardEntry(
                model=name,
                rank=None,
                standing=Standing.NOT_ENOUGH_DATA,
                mean_brier=None,
                forecasts=len(said[name]),
                behind_leader_by=None,
                interval=None,
            )
            for name in sorted(said)
        ),
    )


def _events_as_first_recorded(results: Iterable[KnownResult]) -> dict[int, ReportedEvent]:
    """What the base rate learns from an event that a version did not forecast.

    Without a fitting estimate the event had no such question, so it teaches nothing.
    """
    events = (
        reported_event(result, result.asked_by_event)
        for result in results
        if result.asked_by_event is not None
    )
    return {event.id: event for event in events if event is not None}


def _without(forecasts: ForecastsByEvent, events: Collection[int]) -> ForecastsByEvent:
    return {event_id: f for event_id, f in forecasts.items() if event_id not in events}


def compare_shared(first: ForecastsByEvent, second: ForecastsByEvent) -> Comparison:
    """Like `compare`, but no shared event is an answer here and not an error."""
    return compare_on(shared_events([first, second]), first, second, DEFAULT_SEED)


def further_results_for(so_far: Comparison) -> FurtherResults | None:
    """Only while the comparison is undecided."""
    if so_far.verdict == Verdict.NOT_ENOUGH_DATA:
        # Too early to measure how much results vary, so only the minimum is known.
        minimum = max(MIN_EVENTS - so_far.shared_events, MIN_CLUSTERS - so_far.clusters, 1)
        note = f"{so_far.no_interval_because}. This is the least it takes, not an estimate"
        return FurtherResults(minimum, note)
    if so_far.verdict != Verdict.NO_CLEAR_DIFFERENCE:
        return None
    difference = so_far.mean_difference or 0.0
    if not so_far.spread or abs(difference) < SMALLEST_DIFFERENCE:
        return FurtherResults(
            None, "Both score the same so far, so there is no difference to plan for"
        )
    plan = results_needed(difference, so_far)
    return FurtherResults(plan.estimated_more, plan.note)
