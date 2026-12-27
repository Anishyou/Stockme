from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from stockme.api.schemas import Model, Plain
from stockme.forecasting.obstacles import BlockedBy
from stockme.lab.counting import Call
from stockme.models import Cause, IdeaDecision, LookBackStatus, Question
from stockme.providers import is_fake

type Agreed = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=8)]


class LookBackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: Model
    at_most_usd: Agreed | None = Field(
        default=None,
        description="The `at_most_usd` that the owner has seen. Nothing starts if it has risen. "
        "Only a fake model does without",
    )

    @model_validator(mode="after")
    def _needs_an_amount(self) -> Self:
        return _with_amount(self, self.model, self.at_most_usd)


class PointOut(BaseModel):
    """One thing that supports the explanation, and what it rests on."""

    text: str
    source: str = Field(description="What the agent called it", examples=["C2", "D1", "L3"])
    kind: Literal["claim", "known", "later"] = Field(
        description="claim: a claim of the team. known: a document that the team had. later: one "
        "that was published after the lock"
    )
    role: str | None = Field(description="Whose claim it is")
    claim: str | None
    title: str = Field(description="Of the document, or of the one behind the claim")
    url: str
    published_at: datetime


class IdeaOut(BaseModel):
    """Changes nothing by itself. Only the owner makes a new version of a team from it, with
    POST /api/looking-back/ideas/{look_back_id}/version."""

    change: str
    agent: str = Field(description="A role, or `team` for all of it", examples=["judge", "team"])
    effect: str = Field(description="What to expect from it")
    decision: IdeaDecision


class LookBackOut(BaseModel):
    id: int
    model: str
    made_up: bool = Field(description="Whether a fake model wrote it")
    by_itself: bool = Field(description="False if the owner asked for it")
    status: LookBackStatus
    error: str | None
    about_earlier_result: bool = Field(
        description="Whether the result has been corrected since, so that it no longer counts"
    )
    call: Call = Field(description="Whether the forecast was right, worked out by plain code")
    explanation: str | None
    cause: Cause | None
    cause_text: str | None = Field(description="The cause in words")
    points: list[PointOut]
    points_dropped: int = Field(
        description="Points left out because they named no claim or document that was given, or "
        "because there were more than ten"
    )
    idea: IdeaOut | None
    later_documents: int = Field(description="How many it read from after the lock")
    day_was_over: bool = Field(
        description="Whether the day after the result had ended. If not, later news is missing"
    )
    cost_usd: Plain
    cost_known: bool = Field(description="False if a call counts with all that it could cost")
    started_at: datetime
    finished_at: datetime | None


class ForecastLookBacksOut(BaseModel):
    """What is known about why one forecast turned out as it did."""

    forecast_id: int
    run_id: int
    question: Question
    made_up: bool = Field(description="Whether a fake agent took part in the forecast")
    call: Call | None = Field(description="Null as long as the forecast is not scored")
    cannot: str | None = Field(description="Why nobody can look back on it now")
    running: LookBackOut | None
    newest: LookBackOut | None = Field(
        description="The one that is shown and counted: the newest finished one about the result "
        "as it stands now. One by a real model goes before one by a fake model"
    )
    failed: LookBackOut | None = Field(description="The last try, if it failed")
    earlier: list[LookBackOut] = Field(description="Other finished ones, newest first")


class ShortageOut(BaseModel):
    """What is missing in the monthly budget."""

    model_config = ConfigDict(from_attributes=True)

    limit_usd: Plain
    left_usd: Plain
    needed_usd: Plain


class LookBackRefusalOut(BaseModel):
    """Why none can start now."""

    text: str
    code: BlockedBy | None = Field(description="A fixed word, if there is one that fits")
    shortage: ShortageOut | None = Field(description="Only for budget_too_low")
    agree_usd: Plain | None = Field(
        description="Only for the switch: one can now cost more than the owner agreed to. With "
        "this amount it would start"
    )


class LookBackCostOut(BaseModel):
    usual_usd: Plain | None = Field(description="Null if nobody knows, which the refusal explains")
    at_most_usd: Plain | None = Field(description="The limit of its own that it gets")
    refusal: LookBackRefusalOut | None


class SwitchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_on: bool
    model: Model
    at_most_usd: Agreed | None = Field(
        default=None,
        description="What one may cost at most, as the owner has seen it. Needed to switch it on, "
        "except with a fake model. A dearer one waits until the owner agrees to a new amount",
    )

    @model_validator(mode="after")
    def _needs_an_amount(self) -> Self:
        return _with_amount(self, self.model, self.at_most_usd) if self.is_on else self


def _with_amount[Body: BaseModel](body: Body, model: str, at_most_usd: Decimal | None) -> Body:
    if at_most_usd is None and not is_fake(model):
        raise ValueError("A model that costs money needs at_most_usd, the amount that was shown")
    return body


class SwitchOut(BaseModel):
    """Whether new results are looked back on by themselves."""

    is_on: bool
    model: str | None = Field(description="The last one chosen. Null if none ever was")
    since: datetime | None = Field(description="Only results recorded after this are covered")
    at_most_usd: Plain | None = Field(description="What the owner agreed to spend on each one")
    problem: LookBackRefusalOut | None = Field(
        description="Why a result that is due has to wait, such as a used up monthly budget"
    )


class IdeaOfCallOut(IdeaOut):
    look_back_id: int
    versions: list[int] = Field(description="The numbers of the teams that were made from it")


class WrongCallOut(BaseModel):
    """A forecast that was on the wrong side, and where to read about it."""

    subject_id: int = Field(description="The number of the report or price question")
    run_id: int
    version: str = Field(
        description="The team with its prompts, as on the scoreboard", examples=["12:1"]
    )
    question: Question
    company: str
    ticker: str
    about: str = Field(
        description="The period of a report, or the day of a price question", examples=["2027-Q1"]
    )
    chance: Decimal = Field(description="The chance of a yes that the team gave")
    idea: IdeaOfCallOut | None


class CommonCauseOut(BaseModel):
    cause: Cause
    text: str
    calls: list[WrongCallOut] = Field(description="Newest look back first")


class CausesOut(BaseModel):
    wrong_calls: int = Field(description="How many wrong calls were looked back on")
    is_enough: bool = Field(description="Below this many, there is no pattern to see")
    causes: list[CommonCauseOut] = Field(description="The one named most comes first")
    kept: list[WrongCallOut] = Field(
        description="Ideas that the owner has decided on, although another answer has replaced "
        "theirs. They are in no count"
    )


class InCommonOut(BaseModel):
    """What the wrong calls have in common, over all questions and versions."""

    enough: int = Field(description="So many wrong calls it takes to see a pattern")
    real: CausesOut
    made_up: CausesOut = Field(
        description="Those with a fake agent, or that a fake model looked back on"
    )


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: IdeaDecision = Field(description="undecided takes an earlier decision back")
