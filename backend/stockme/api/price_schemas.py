"""Questions about the share price: where they stand, what they cost and how they turned out."""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from stockme.api.chat import EstimateOut, ReadingOut
from stockme.api.event_schemas import Reason
from stockme.api.schemas import AskedCloseOut, CompanyOut, Plain
from stockme.forecasting.obstacles import BlockedBy
from stockme.models import Horizon
from stockme.questions.recorder import Recorded

Level = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=4)]


class PriceQuestionIn(BaseModel):
    """Asks whether the share closes above a level on a day. All figures come from the stored
    daily prices. What can be chosen is which day and which level."""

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


class PriceState(StrEnum):
    NO_FORECAST = "no_forecast"
    RUNNING = "running"
    LOCKED = "locked"
    TOO_LATE = "too_late"
    RESULT_MISSING = "result_missing"
    RESULT_RECORDED = "result_recorded"


class PriceQuestionOut(AskedCloseOut):
    company: CompanyOut
    state: PriceState = Field(
        description="Until the day ends: no_forecast, running (a run is on, nothing locked yet), "
        "locked (at least one forecast) or too_late (the deadline passed without one). After it: "
        "result_missing or result_recorded, which happens by itself once the close is known"
    )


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


class RunCostOut(BaseModel):
    """What a run of a lineup on this question would cost, and whether it could start now."""

    estimate: EstimateOut
    reading: ReadingOut | None
    can_start: bool
    reason: str | None = Field(description="Why it cannot start")
    blocked_by: BlockedBy | None = Field(description="The same as a fixed word")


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
    question_id: int | None = Field(description="If it is one of our questions already")


class MarketQuestionsOut(BaseModel):
    note: str
    questions: list[MarketQuestionOut]
