"""The answers of the Lab. Pure calculation that takes a while, so run it in a thread."""

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

from stockme.evaluation import (
    CalibrationGroup,
    Comparison,
    Forecast,
    Leaderboard,
    LeaderboardEntry,
    Prior,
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
from stockme.lab.counting import Counted, LeftOut, Scored, count_forecasts, reported_event
from stockme.lab.records import JudgeAnswer, KnownResult, Records, Version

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
    """The version comes first in the comparison, so below zero it beats the base rate."""

    mean_brier: float
    comparison: Comparison


@dataclass(frozen=True, slots=True)
class ScoreboardRow:
    """Without a scored event there is no score, rather than a misleading 0. There is no base
    rate for levels that somebody chose, see topics.py."""

    summary: VersionSummary
    mean_brier: MeanBrier | None
    base_rate: AgainstBaseRate | None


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
    board: Leaderboard
    costs: Mapping[str, JudgeCost]


def scoreboard(records: Records) -> list[ScoreboardRow]:
    counted = count_forecasts(records)
    usual = _events_as_first_recorded(records.results.values())
    return [
        _row(version, counted.get(version.key, Counted()), usual, records.prior)
        for version in records.versions
    ]


def _row(
    version: Version, own: Counted, usual: Mapping[int, ReportedEvent], prior: Prior | None
) -> ScoreboardRow:
    summary = VersionSummary(version, len(own.scored), own.left_out)
    if not own.scored:
        return ScoreboardRow(summary, None, None)
    medians = own.medians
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
        None if prior is None else _against_base_rate(own, medians, usual, prior),
    )


def _against_base_rate(
    own: Counted, medians: ForecastsByEvent, usual: Mapping[int, ReportedEvent], prior: Prior
) -> AgainstBaseRate:
    # The base rate answers the same questions as this version, so for the events
    # that it forecast, its own estimates decide what was a yes.
    events = {**usual, **{event_id: s.event for event_id, s in own.scored.items()}}
    usual_forecasts = {
        f.event.id: f for f in base_rate(events.values(), prior) if f.event.id in own.scored
    }
    return AgainstBaseRate(
        mean_brier=version_score(usual_forecasts.values()).mean_brier,
        comparison=_compare(medians, usual_forecasts),
    )


def compare_versions(records: Records, first: Version, second: Version) -> Duel:
    counted = count_forecasts(records)
    one = counted.get(first.key, Counted())
    two = counted.get(second.key, Counted())
    # Different estimates are different questions, even when both have the same answer.
    different = {
        event_id
        for event_id in one.scored.keys() & two.scored.keys()
        if one.scored[event_id].forecast.asked != two.scored[event_id].forecast.asked
    }
    comparison = _compare(_without(one.medians, different), _without(two.medians, different))
    return Duel(
        first=VersionSummary(first, len(one.scored), one.left_out),
        second=VersionSummary(second, len(two.scored), two.left_out),
        different_estimates=len(different),
        comparison=comparison,
        further_results=_further_results(comparison),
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
    if shared == different:
        return ModelRanking(len(different), _board_without_events(said), costs)
    board = leaderboard(
        {
            name: [
                forecast for event_id, (_, forecast, _) in own.items() if event_id not in different
            ]
            for name, own in said.items()
        }
    )
    # The board only saw the events that it could use.
    entries = tuple(replace(e, forecasts=len(said[e.model])) for e in board.entries)
    return ModelRanking(len(different), replace(board, entries=entries), costs)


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


def _compare(first: ForecastsByEvent, second: ForecastsByEvent) -> Comparison:
    """Like `compare`, but no shared event is an answer here and not an error."""
    return compare_on(shared_events([first, second]), first, second, DEFAULT_SEED)


def _further_results(so_far: Comparison) -> FurtherResults | None:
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
