"""What belongs to one event: where it stands, its results and the list of its runs."""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)

from stockme.api.schemas import (
    MADE_FROM,
    VERSION,
    CurrencyCode,
    Eps,
    EventOut,
    MadeFromOut,
    Plain,
    storable_text,
)
from stockme.lab.counting import Call
from stockme.models import EpsBasis, Question, RunStatus

# A share cannot lose more than all of its value.
Percent = Annotated[Decimal, Field(ge=-100, max_digits=10, decimal_places=4)]
Reason = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1000),
    AfterValidator(storable_text),
]


class EventState(StrEnum):
    """Where an event stands. Before the report the runs decide, after it the results."""

    NO_FORECAST = "no_forecast"
    RUNNING = "running"
    LOCKED = "locked"
    RESULT_MISSING = "result_missing"
    RESULT_INCOMPLETE = "result_incomplete"
    RESULT_RECORDED = "result_recorded"


class EventWithState(EventOut):
    state: EventState = Field(
        description="Before the report: no_forecast, running (a run is on, nothing locked yet) "
        "or locked (at least one forecast). Once it is out: result_missing, result_incomplete "
        "(recorded for one of the two questions) or result_recorded (for both)"
    )
    made_up: bool = Field(
        description="Whether every forecast of it that is locked has a fake agent behind it. "
        "False without a forecast"
    )


class ReportForecastOut(BaseModel):
    """The first forecast of a team of agents, as the page of the report shows it. Chosen by when
    it locked and never by what it says. One model alone only counts here if there is no team,
    and fake agents only if there is nothing real."""

    question: Question = Field(description="eps_beat, or beats_index without an estimate")
    median: Plain = Field(description="The chance of a yes")
    made_up: bool = Field(description="Whether at least one agent behind it is a fake one")
    call: Call | None = Field(description="Whether it was right. Null until it can be scored")


class EventListed(EventWithState):
    forecast: ReportForecastOut | None = Field(description="Null until one has locked in time")


class EarlierReportOut(BaseModel):
    """The calendar source names a time for this report that is before ours, or already had the
    reported EPS before our time. Forecasts that locked after `report_at` of this are not scored
    until that of the event is corrected, or this one is refused with `refused_source_time`."""

    model_config = ConfigDict(from_attributes=True)

    source: str
    report_date: date
    hour: Literal["bmo", "amc", "dmh"] | None = Field(
        description="Before the market opens, after it closes, in between, or not known. Null as "
        "well for a German company, and if the source had the reported EPS before that hour"
    )
    report_at: datetime = Field(description="The earliest moment that this can mean")
    seen_at: datetime | None = Field(
        description="When the source was first seen with the reported EPS, if that was before our "
        "time. Later lines of the source do not undo it"
    )


class TimeDecisionOut(BaseModel):
    """What the owner decided when the source named an earlier time."""

    refused_source_time: datetime | None = Field(
        description="The time of the source that was refused, so ours stays. Null if ours was "
        "changed instead, or if the refusal was taken back, which null in PATCH does"
    )
    decided_at: datetime
    result_was_known: bool = Field(
        description="A result of this report was recorded here by then, or the source had the "
        "reported EPS. So whoever decided could know which forecasts gain from it"
    )


class EventDetailOut(EventWithState):
    earlier_report: EarlierReportOut | None = Field(
        description="Set while the owner has to decide which report time is right"
    )
    time_decision: TimeDecisionOut | None


class _ResultIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_url: HttpUrl
    reason: Reason | None = Field(
        None, description="Only for a correction, which needs one. The first result has none"
    )
    corrects: int | None = Field(
        None,
        ge=1,
        description="Only for a correction, which needs it: the `number` of the result that it "
        "corrects. If that is not the newest one of this question, the correction is refused",
    )

    @model_validator(mode="after")
    def says_what_it_corrects(self) -> Self:
        if (self.reason is None) != (self.corrects is None):
            raise ValueError(
                "a correction needs both a reason and, as corrects, the number of the result "
                "that it corrects. A first result has neither"
            )
        return self


class EpsResultIn(_ResultIn):
    question: Literal[Question.EPS_BEAT]
    reported_eps: Eps
    eps_basis: EpsBasis
    currency: CurrencyCode = Field(description="A known one, or the one of the event")


class IndexResultIn(_ResultIn):
    """Both changes in percent, in the first session that could react to the report."""

    question: Literal[Question.BEATS_INDEX]
    share_change_pct: Percent = Field(examples=["3.25"])
    index_change_pct: Percent = Field(examples=["-0.4"])


ResultIn = Annotated[EpsResultIn | IndexResultIn, Field(discriminator="question")]


class ResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    question: Question
    number: int = Field(description="1 is the first result. The highest number counts")
    reported_eps: Decimal | None
    eps_basis: EpsBasis | None
    currency: str | None
    share_change_pct: Decimal | None
    index_change_pct: Decimal | None
    index_name: str | None
    event_eps_estimate: Decimal | None = Field(
        description="The event's estimate when its first result was recorded, for the base rate"
    )
    source_url: str
    reason: str | None
    recorded_at: datetime


class EventRunOut(BaseModel):
    """One line of the list. `GET /api/runs/{id}` has the agents and forecasts."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    lineup_id: int
    lineup_name: str
    made_up: bool = Field(description="Whether at least one of its agents is a fake one")
    prompt_version: str | None
    version: str | None = Field(description=VERSION, examples=["12:1"])
    made_from: MadeFromOut | None = Field(description=MADE_FROM)
    by_itself: bool = Field(description="Nobody pressed start, see `/api/by-itself`")
    status: RunStatus
    error: str | None
    started_at: datetime
    finished_at: datetime | None
    budget_usd: Plain
    spent_usd: Plain
    locked_at: datetime | None = Field(
        description="When its first forecast was locked. The other one follows at once"
    )
    counts_for: list[Question] = Field(
        description="The questions for which its forecast counts for its version, because it was "
        "the first to lock. Whether it could be scored, the forecast says itself"
    )
