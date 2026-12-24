"""One version beside everybody else who answered: the base rate, Polymarket and one model alone.

Each of them is compared on its own, and always on the events that both answered. The rules are in
docs/specs/034-comparison.md. Pure calculation that takes a while, so run it in a thread.
"""

from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from stockme.evaluation import Comparison, Forecast, version_score
from stockme.evaluation.events import ForecastsByEvent
from stockme.lab.counting import Counted, count_forecasts
from stockme.lab.market import WHY_NO_PRICE, NoPrice, price_that_counts
from stockme.lab.records import Records, Version
from stockme.lab.summaries import (
    FurtherResults,
    VersionSummary,
    compare_shared,
    further_results_for,
    to_beat,
    unequal_events,
    without,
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
    DIFFERENT_SESSIONS = "different_sessions"


Reason = NoChance | NoPrice | NoAnswer

WHY: Mapping[Reason, str] = {
    **{reason: text for reason, text in WHY_NO_PRICE.items()},
    NoChance.DURING_TRADING: "The forecast locked while the exchange was open. It may have seen "
    "the price of that moment, and only closes are stored",
    NoChance.CLOSES_MISSING: "The last close before the lock is not known, or too few before it",
    NoAnswer.NO_FORECAST: "This model alone has no forecast of it that is scored",
    NoAnswer.DIFFERENT_ESTIMATES: "The two were asked about different estimates",
    NoAnswer.DIFFERENT_SESSIONS: "The exchange opened or closed between the two locks, so one of "
    "them could know more",
}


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


def set_beside(
    records: Records,
    question: Question,
    version: Version,
    markets: Mapping[int, MarketPrice],
) -> tuple[VersionSummary, Sequence[Beside]]:
    """`markets` has the saved prices of the forecasts of this version, by forecast."""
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

    for other in records.versions:
        # Answers that a fake model made up are no measure for a real one.
        if other.one_model and other.key != version.key and other.made_up <= version.made_up:
            theirs = counted.get(other.key, Counted())
            summary = VersionSummary(other, len(theirs.scored), theirs.left_out)
            yield _pair(Who.ONE_MODEL, summary, own, *_one_model(own, theirs))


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


def _one_model(own: Counted, other: Counted) -> tuple[ForecastsByEvent, Counter[Reason]]:
    different, later = unequal_events(own, other)
    left_out = Counter[Reason](
        {
            NoAnswer.NO_FORECAST: len(own.scored.keys() - other.scored.keys()),
            NoAnswer.DIFFERENT_ESTIMATES: len(different),
            NoAnswer.DIFFERENT_SESSIONS: len(later),
        }
    )
    return without(other.medians, different | later), +left_out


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
