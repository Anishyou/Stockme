"""Questions about the share price: where they stand, what they cost and how they turned out."""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from stockme.api.chat import CountingOut, DocumentSizeIn, EstimateOut, ReadingOut
from stockme.api.event_schemas import Reason
from stockme.api.schemas import (
    VERSION,
    Agents,
    AskedCloseOut,
    CompanyOut,
    DocumentsOfRun,
    Plain,
    SavedLineup,
    reads_one_or_the_other,
)
from stockme.forecasting.obstacles import BlockedBy
from stockme.lab.counting import Call
from stockme.models import Horizon, LevelKind
from stockme.questions.recorder import Recorded
from stockme.questions.terms import Refusal

Level = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=4)]


class PriceWish(BaseModel):
    """What can be chosen of a question: which day and which level."""

    model_config = ConfigDict(extra="forbid")

    horizon: Horizon | None = Field(
        default=None, description="Takes the usual day: about a week, a month or three months on"
    )
    day: date | None = Field(
        default=None, description="A trading day, in place of the horizon. It decides the horizon"
    )
    level: Level | None = Field(
        default=None, description="Without it, the last known close, so the question is who goes up"
    )

    @model_validator(mode="after")
    def names_one_day(self) -> Self:
        if (self.horizon is None) == (self.day is None):
            raise ValueError("give either a horizon or a day")
        return self


class _Terms(BaseModel):
    """Everything that a question says, as in `AskedCloseOut`."""

    model_config = ConfigDict(from_attributes=True)

    day: date
    level: Decimal
    level_kind: LevelKind
    last_close: Decimal
    last_close_day: date
    currency: str
    horizon: Horizon
    lock_before: datetime
    closes_at: datetime


class PriceTermsOut(_Terms):
    """The terms that a question would get now."""


class SeenTermsIn(_Terms):
    """The answer of the preview, sent back unchanged."""

    model_config = ConfigDict(extra="forbid")


class PriceQuestionIn(PriceWish):
    """Asks whether the share closes above a level on a day. All figures come from the stored
    daily prices. What can be chosen is which day and which level."""

    seen: SeenTermsIn | None = Field(
        default=None,
        description="What the preview answered. If the question would now say anything else, it is "
        "refused with terms_changed. Without it, the question is stored as it comes out",
    )


class AskRefusedOut(BaseModel):
    """Why a question cannot be asked. What does not apply is null."""

    detail: str = Field(description="For people")
    code: Refusal = Field(
        description="The same as a fixed word. close_too_old: the last close is not from one of "
        "the last two trading days. outside_calendar: trading days are not known that far ahead. "
        "no_trading_day: a weekend, a holiday or a day that has passed"
    )
    question_id: int | None = Field(description="With asked_already, the question that is there")
    last_close: Decimal | None = Field(
        description="These three with close_too_old, other_currency and level_too_far"
    )
    last_close_day: date | None
    currency: str | None


class BadInputProblem(BaseModel):
    type: str
    loc: list[str | int]
    msg: str


class BadInputOut(BaseModel):
    """The request itself has a wrong form, as everywhere in this API."""

    detail: list[BadInputProblem]


class PriceState(StrEnum):
    NO_FORECAST = "no_forecast"
    RUNNING = "running"
    LOCKED = "locked"
    TOO_LATE = "too_late"
    RESULT_MISSING = "result_missing"
    RESULT_RECORDED = "result_recorded"


class ListedForecastOut(BaseModel):
    """One forecast of the question, chosen by when it locked and never by what it says."""

    run_id: int
    version: str = Field(description=VERSION, examples=["12:p1"])
    median: Plain = Field(description="The chance of a yes")
    locked_at: datetime
    locked_during_trading: bool
    made_up: bool = Field(description="Whether at least one agent behind it is a fake one")
    versions: int = Field(
        description="How many versions have locked a forecast, this one included. It is the first "
        "of them. Versions with fake agents only count here if there are no others, and so do "
        "those of one model alone"
    )
    one_model: str | None = Field(
        description="The model, if it answered alone. Only shown if no team of agents has locked"
    )
    call: Call | None = Field(description="Whether it was right. Null until it can be scored")


class ListedResultOut(BaseModel):
    """The newest one."""

    close: Decimal
    shares: Plain = Field(
        description="What one share has become by splits. The close times this counts"
    )
    currency: str
    answer: bool | None = Field(
        description="True if it closed above the level. Null if the close is in another currency"
    )


class PriceQuestionOut(AskedCloseOut):
    company: CompanyOut
    state: PriceState = Field(
        description="Until the day ends: no_forecast, running (a run is on, nothing locked yet), "
        "locked (at least one forecast) or too_late (the deadline passed without one). After it: "
        "result_missing or result_recorded, which happens by itself once the close is known"
    )
    forecast: ListedForecastOut | None
    result: ListedResultOut | None


class PriceResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    question_id: int
    number: int = Field(description="1 is the first result. The highest number counts")
    close: Decimal = Field(description="As published on that day")
    shares: Plain = Field(
        description="What one share has become by splits since the level was set. The close times "
        "this is compared with the level"
    )
    currency: str
    source: str
    reason: str | None
    recorded_at: datetime


class RecheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Reason = Field(description="Kept with the result, if it changes")


class RecheckOut(BaseModel):
    outcome: Recorded = Field(
        description="new: the result was recorded or corrected. same: nothing has changed. "
        "no_close: there is no close of that day. splits_unknown: there is one, but it is not "
        "clear yet whether the shares were split"
    )
    note: str | None = Field(
        default=None,
        exclude_if=lambda note: note is None,
        description="Why nothing was recorded, only for splits_unknown",
    )
    result: PriceResultOut | None = Field(description="The newest one")


OwnDocuments = Annotated[
    list[DocumentSizeIn],
    Field(max_length=100, description="For the estimate. Without them, stored ones count"),
]


class RunCostIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agents: Agents = Field(description="As they would be saved. Nothing is stored here")
    lineup_id: SavedLineup = None
    documents: OwnDocuments = []
    documents_of_run: DocumentsOfRun | None = None

    @model_validator(mode="after")
    def check_reading(self) -> Self:
        reads_one_or_the_other(self.documents, self.documents_of_run)
        return self


class RunCostOfNewIn(PriceWish):
    """The question that would be asked, and the agents that would answer it"""

    agents: Agents = Field(description="As they would be saved. Nothing is stored here")
    lineup_id: SavedLineup = None
    documents: OwnDocuments = []


class RunCostOut(BaseModel):
    """What a run of a lineup on this question would cost, and whether it could start now."""

    estimate: EstimateOut
    reading: ReadingOut | None
    can_start: bool
    reason: str | None = Field(description="Why it cannot start")
    blocked_by: BlockedBy | None = Field(description="The same as a fixed word")
    counting: CountingOut | None = Field(default=None, description="Null: nothing to say")


class MarketQuestionOut(BaseModel):
    """A question that Polymarket asks too. Create it with this day and level."""

    day: date
    level: Decimal
    horizon: Horizon | None = Field(description="Null if it can no longer be asked here")
    traded: bool = Field(
        description="Whether anybody has traded it. If nobody has, there is no price to compare"
    )
    can_ask: bool
    reason: str | None = Field(description="Why it cannot be asked here")
    code: Refusal | None = Field(description="The same as a fixed word")
    question_id: int | None = Field(description="If it is one of our questions already")


class MarketQuestionsOut(BaseModel):
    note: str
    questions: list[MarketQuestionOut]
