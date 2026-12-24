from pydantic import BaseModel, ConfigDict, Field

from stockme.api.schemas import Plain
from stockme.evaluation import Standing, Verdict
from stockme.models import Horizon, LevelKind, Question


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


class ScoreboardRowOut(VersionOut):
    runs: int = Field(description="All runs, also failed and repeated ones")
    cost_usd: Plain = Field(
        description="Of all these runs, for both questions together. "
        "Calls with an unclear cost count with everything reserved for them"
    )
    mean_brier: MeanBrierOut | None
    base_rate: BaseRateOut | None = Field(
        description="Empty without a scored event. Also empty for closes_above with a chosen "
        "level, since a yes depends on how far away it was chosen"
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
    shared_events: int
    clusters: int
    not_ranked_because: str | None
    entries: list[LeaderboardEntryOut]
