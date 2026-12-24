"""One version beside everybody else who answered: the base rate, Polymarket and one model alone.

Each of them is compared on its own, and always on the events that both answered. The rules are in
docs/specs/034-comparison.md. Pure calculation that takes a while, so run it in a thread.
"""

from collections import Counter
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from stockme.evaluation import Comparison, Forecast, version_score
from stockme.evaluation.events import ForecastsByEvent
from stockme.lab.counting import Counted, answered_before, count_forecasts
from stockme.lab.market import NoPrice, price_that_counts, why_no_price
from stockme.lab.reading import read_the_same
from stockme.lab.records import LockedForecast, Records, Version
from stockme.lab.summaries import (
    FurtherResults,
    VersionSummary,
    compare_shared,
    further_results_for,
    to_beat,
)
from stockme.markets import MarketPrice
from stockme.models import Question
from stockme.questions.price_only import NoChance


class Who(StrEnum):
    BASE_RATE = "base_rate"
    POLYMARKET = "polymarket"
    ONE_MODEL = "one_model"


class NoAnswer(StrEnum):
    """Why one model alone has no answer to an event that the version was scored on."""

    NO_FORECAST = "no_forecast"
    DIFFERENT_ESTIMATES = "different_estimates"
    ANSWERED_BEFORE = "answered_before"
    DIFFERENT_SESSIONS = "different_sessions"
    DIFFERENT_DOCUMENTS = "different_documents"


Reason = NoChance | NoPrice | NoAnswer

WHY: Mapping[NoChance | NoAnswer, str] = {
    NoChance.DURING_TRADING: "The forecast locked while the exchange was open. It may have seen "
    "the price of that moment, and only closes are stored",
    NoChance.CLOSES_MISSING: "The last close before the lock is not known, or too few before it",
    NoAnswer.NO_FORECAST: "This model alone has no forecast of it that is scored",
    NoAnswer.DIFFERENT_ESTIMATES: "The two were asked about different estimates",
    NoAnswer.ANSWERED_BEFORE: "The same model had answered this alone before, and only its first "
    "answer can count",
    NoAnswer.DIFFERENT_SESSIONS: "The exchange opened or closed between the two locks, so one of "
    "them could know more",
    NoAnswer.DIFFERENT_DOCUMENTS: "The two did not read the same documents, so one of them could "
    "know more",
}


def why(question: Question, reason: Reason) -> str:
    """Without a full stop."""
    return why_no_price(question, reason) if isinstance(reason, NoPrice) else WHY[reason]


def unequal(ours: LockedForecast, alone: LockedForecast, again: Collection[int]) -> NoAnswer | None:
    """Why one model alone cannot be compared with the agents, although both have answered. It
    does not matter who was first, nor what they said. `again` has the ids of repeated answers."""
    if ours.asked != alone.asked:
        return NoAnswer.DIFFERENT_ESTIMATES
    if alone.id in again or ours.id in again:
        return NoAnswer.ANSWERED_BEFORE
    if ours.bells != alone.bells:
        return NoAnswer.DIFFERENT_SESSIONS
    if not read_the_same(ours, alone):
        return NoAnswer.DIFFERENT_DOCUMENTS
    return None


@dataclass(frozen=True, slots=True)
class MeanErrors:
    """Brier scores of both on the shared events. Lower is better."""

    version: float
    other: float


@dataclass(frozen=True, slots=True)
class Beside:
    """`other` is only there for one model alone. The version that is looked at comes first in
    the comparison, so below zero it beats the other. Shared and left out events add up to all
    events on which it was scored."""

    who: Who
    other: VersionSummary | None
    mean_errors: MeanErrors | None
    comparison: Comparison
    further_results: FurtherResults | None
    left_out: Counter[Reason] = field(default_factory=Counter)


def models_beside(records: Records, version: Version) -> list[Version]:
    """Each other version that is one model alone. Answers that a fake model made up are no measure
    for a real one."""
    return [
        other
        for other in records.versions
        if other.one_model and other.key != version.key and other.made_up <= version.made_up
    ]


def set_beside(
    records: Records,
    question: Question,
    version: Version,
    markets: Mapping[int, MarketPrice],
) -> tuple[VersionSummary, Sequence[Beside]]:
    """`markets` has the saved prices of the forecasts of this version, by forecast. The records
    need to say what was read."""
    counted = count_forecasts(records)
    own = counted.get(version.key, Counted())
    summary = VersionSummary(version, len(own.scored), own.left_out)
    return summary, list(_everybody(records, counted, own, question, version, markets))


def _everybody(
    records: Records,
    counted: Mapping[str, Counted],
    own: Counted,
    question: Question,
    version: Version,
    markets: Mapping[int, MarketPrice],
) -> Iterator[Beside]:
    usual, unknown = to_beat(records).forecasts(own) if own.scored else ({}, Counter())
    yield _pair(Who.BASE_RATE, None, own, usual, Counter[Reason](unknown))

    priced, unpriced = _market(question, own, markets)
    yield _pair(Who.POLYMARKET, None, own, priced, unpriced)

    again = answered_before(records.forecasts)
    for other in models_beside(records, version):
        theirs = counted.get(other.key, Counted())
        summary = VersionSummary(other, len(theirs.scored), theirs.left_out)
        yield _pair(Who.ONE_MODEL, summary, own, *_one_model(own, theirs, again))


def _market(
    question: Question, own: Counted, markets: Mapping[int, MarketPrice]
) -> tuple[ForecastsByEvent, Counter[Reason]]:
    found, left_out = {}, Counter[Reason]()
    for event_id, scored in own.scored.items():
        price = price_that_counts(question, markets.get(scored.forecast.id))
        if isinstance(price, NoPrice):
            left_out[price] += 1
        else:
            found[event_id] = Forecast(scored.event, float(price))
    return found, left_out


def _one_model(
    own: Counted, other: Counted, again: Collection[int]
) -> tuple[ForecastsByEvent, Counter[Reason]]:
    found, left_out = {}, Counter[Reason]()
    for event_id, scored in own.scored.items():
        theirs = other.scored.get(event_id)
        if theirs is None:
            left_out[NoAnswer.NO_FORECAST] += 1
        elif reason := unequal(scored.forecast, theirs.forecast, again):
            left_out[reason] += 1
        else:
            found[event_id] = theirs.median
    return found, left_out


def _pair(
    who: Who,
    other: VersionSummary | None,
    own: Counted,
    theirs: ForecastsByEvent,
    left_out: Counter[Reason],
) -> Beside:
    mine = own.medians
    comparison = compare_shared(mine, theirs)
    shared = mine.keys() & theirs.keys()
    errors = (
        MeanErrors(
            version=version_score(mine[event_id] for event_id in shared).mean_brier,
            other=version_score(theirs[event_id] for event_id in shared).mean_brier,
        )
        if shared
        else None
    )
    return Beside(who, other, errors, comparison, further_results_for(comparison), left_out)
