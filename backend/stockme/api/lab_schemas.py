from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from stockme.api.schemas import MADE_FROM, MadeFromOut, Plain
from stockme.evaluation import Standing, Verdict
from stockme.lab.beside import Reason, Who
from stockme.models import Horizon, LevelKind, Question, VersionDecision


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def is_missing(value: object) -> bool:
    return value is None


class _About(BaseModel):
    """What the numbers are about. The last two are left out, except for closes_above."""

    question: Question
    horizon: Horizon | None = Field(default=None, exclude_if=is_missing)
    level: LevelKind | None = Field(default=None, exclude_if=is_missing)


class LeftOutOut(_Out):
    """Forecasts that are not scored. Each is counted once, under the first reason that fits."""

    not_first_run: int = Field(description="The version had locked an earlier forecast")
    locked_late: int = Field(description="The report turned out to be earlier than the lock")
    time_disputed: int = Field(
        description="The calendar source says that the report was out before the lock, and the "
        "owner has not decided yet. See `earlier_report` in GET /api/events/{id}"
    )
    not_reported_yet: int = Field(description="For closes_above, the day has not ended yet")
    result_missing: int = Field(
        description="The report is out, but nobody recorded its result. For closes_above, the "
        "close of the day is not known, or there was none"
    )
    does_not_match: int = Field(
        description="The result has another basis, currency or index than the forecast"
    )


class VersionOut(_Out):
    version: str = Field(description="Names this version in other requests", examples=["12:1"])
    lineup_id: int
    lineup_name: str
    prompt_version: str
    one_model: str | None = Field(
        description="The model, if this version is one model alone: a single judge that reads the "
        "documents itself. Null for a team, and for one with an instruction of the owner, which "
        "is no plain model any more"
    )
    made_from: MadeFromOut | None = Field(description=MADE_FROM)
    events: int = Field(description="Scored events")
    left_out: LeftOutOut


class IntervalOut(_Out):
    low: float
    high: float


class ComparisonOut(_Out):
    verdict: Verdict
    shared_events: int
    clusters: int = Field(
        description="Seasons with shared events, counted per country. For closes_above, separate "
        "periods with shared questions, in which both countries count together"
    )
    mean_difference: float | None = Field(
        description="Brier score of the first minus the second. Below zero, the first is better"
    )
    interval: IntervalOut | None = Field(description="95% interval of the difference")
    no_interval_because: str | None


class MeanBrierOut(_Out):
    """Lower is better."""

    median: float = Field(description="The one that counts")
    geometric_mean: float
    mean: float


class BaseRateOut(_Out):
    mean_brier: float = Field(description="On the same events as the version")
    comparison: ComparisonOut = Field(description="The version is the first, the base rate second")


class WithoutBaseRateOut(_Out):
    """Scored forecasts that the comparison leaves out, each counted once."""

    during_trading: int = Field(
        description="Locked while the exchange was open. Such a forecast may have seen the price "
        "of that moment, and only closes are stored. Runs outside trading hours count"
    )
    closes_missing: int = Field(
        description="The last close before the lock is not known, or too few before it"
    )


class ScoreboardRowOut(VersionOut):
    runs: int = Field(description="All runs, also failed and repeated ones")
    cost_usd: Plain = Field(
        description="Of all these runs, for both questions together. "
        "Calls with an unclear cost count with everything reserved for them"
    )
    mean_brier: MeanBrierOut | None
    base_rate: BaseRateOut | None = Field(
        description="Empty without a scored event. For closes_above this is not a share of yes "
        "but a price-only forecast: the chance that a share without a direction gets there from "
        "its last close before the lock, given how much it moved before. It covers only the "
        "events that have one, and is empty without any"
    )
    without_base_rate: WithoutBaseRateOut | None = Field(
        default=None, exclude_if=is_missing, description="Only for closes_above"
    )


class ScoreboardOut(_About):
    """Not a ranking: the versions were scored on different events."""

    events_with_result: int
    versions: list[ScoreboardRowOut] = Field(description="Newest first")


class FurtherResultsOut(_Out):
    more: int | None
    note: str = Field(description="Says what `more` assumes and belongs next to it")


class DuelOut(_About):
    first: VersionOut
    second: VersionOut
    different_estimates: int = Field(
        description="Events left out because the two were asked about different estimates"
    )
    different_sessions: int | None = Field(
        default=None,
        exclude_if=is_missing,
        description="Only for closes_above: questions left out because one forecast locked after "
        "a further session had opened or closed, and so could know more",
    )
    answered_before: int | None = Field(
        default=None,
        exclude_if=is_missing,
        description="Only between a team and one model alone, or a new version and the team that "
        "it was made from: events left out because the same model had answered them alone before, "
        "in another lineup. Only its first answer can count",
    )
    different_documents: int | None = Field(
        default=None,
        exclude_if=is_missing,
        description="Only between a team and one model alone, or a new version and the team that "
        "it was made from: events left out because the two did not read the same documents, and so "
        "one could know more",
    )
    before_saved: int | None = Field(
        default=None,
        exclude_if=is_missing,
        description="Only between a new version and the team that it was made from: events left "
        "out because one of them had answered before the new version was saved",
    )
    comparison: ComparisonOut
    further_results: FurtherResultsOut | None = Field(description="Empty once it is decided")


class CalibrationGroupOut(_Out):
    low: float
    high: float
    forecasts: int
    mean_forecast: float | None
    share_of_yes: float | None


class CalibrationOut(_About):
    version: VersionOut
    groups: list[CalibrationGroupOut] = Field(description="Empty without a scored event")


class LeaderboardEntryOut(_Out):
    model: str
    rank: int | None
    standing: Standing
    mean_brier: float | None = Field(description="On the shared events only")
    forecasts: int = Field(description="All scored events that this model judged")
    behind_leader_by: float | None
    interval: IntervalOut | None = Field(
        description="Wider than 95% alone: 95% is the share for the whole leaderboard"
    )
    cost_per_event_usd: Plain | None = Field(
        description="What the answers behind `forecasts` cost on average: the calls of that one "
        "judge in that run, with its retries. Each answers both questions. Other agents, other "
        "judges and repeated or failed runs are not in it. Empty if none has a known cost"
    )
    cost_unclear: int = Field(
        description="How many of `forecasts` are not in this cost, because a call broke off and "
        "its price is not known. They may have cost more than the others"
    )


class LeaderboardOut(_About):
    lineup_id: int | None
    different_estimates: int = Field(
        description="Events left out because the models were asked about different estimates"
    )
    different_sessions: int | None = Field(
        default=None,
        exclude_if=is_missing,
        description="Only for closes_above: questions left out because not all locked between "
        "the same opening and close of a session",
    )
    shared_events: int
    clusters: int
    not_ranked_because: str | None
    entries: list[LeaderboardEntryOut]


class MeanErrorsOut(_Out):
    """Brier scores on the shared events. Lower is better."""

    version: float
    other: float


class NotSharedOut(BaseModel):
    reason: Reason
    events: int
    text: str = Field(description="The reason for people")


class BesideOut(_Out):
    who: Who = Field(
        description="base_rate: for closes_above the price-only forecast, as on the scoreboard. "
        "polymarket: its price at the lock, taken as a chance. one_model: a version that is a "
        "single judge and nobody else"
    )
    other: VersionOut | None = Field(description="Only for one_model: which version it is")
    mean_errors: MeanErrorsOut | None = Field(
        description="Of both, on the events that both answered and on no others. So the error of "
        "the version differs from one line to the next. Null without such an event"
    )
    comparison: ComparisonOut = Field(description="The version is the first, the other the second")
    further_results: FurtherResultsOut | None = Field(description="Null once it is decided")
    left_out: list[NotSharedOut] = Field(
        description="Scored events of the version without a fair answer of the other. With the "
        "shared events they add up to `events` of the version"
    )


class BesideAllOut(_About):
    """One version beside everybody else who answered the same."""

    version: VersionOut
    beside: list[BesideOut] = Field(
        description="First the base rate, then Polymarket, then each version that is one model "
        "alone, newest first. Fake ones only stand beside a version with fake agents"
    )


class TestLeftOutOut(_Out):
    events: int
    text: str = Field(description="Why, without a full stop")


class IdeaTestOut(_Out):
    """A new version beside the team that it was made from. Only questions count that both have
    answered after it was saved, with the same documents."""

    lineup_id: int = Field(description="Of the new version. Names the test")
    lineup_name: str
    made_from: MadeFromOut
    made_up: bool = Field(description="Whether a fake agent takes part")
    decision: VersionDecision
    starts_by_itself: bool = Field(
        description="Whether forecasts of the new team start by themselves now. Dropping it does "
        "not switch that off"
    )
    decided_at: datetime | None
    waiting: int = Field(description="Questions that both have answered and nobody can score yet")
    left_out: list[TestLeftOutOut] = Field(
        description="Scored questions that both have answered, but that do not count here"
    )
    comparison: ComparisonOut = Field(description="The new version is the first")
    further_results: FurtherResultsOut | None = Field(description="Empty once it is decided")


class IdeaTestsOut(_About):
    tests: list[IdeaTestOut] = Field(
        description="Open ones first, then those to keep and those that were dropped"
    )
