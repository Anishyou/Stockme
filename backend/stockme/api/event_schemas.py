"""What belongs to one event: its results and the list of its runs."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl, StringConstraints

from stockme.api.schemas import Currency, Eps, Plain, storable_text
from stockme.models import EpsBasis, Question, RunStatus

# A share cannot lose more than all of its value.
Percent = Annotated[Decimal, Field(ge=-100, max_digits=10, decimal_places=4)]
Reason = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1000),
    AfterValidator(storable_text),
]


class _ResultIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_url: HttpUrl
    reason: Reason | None = Field(
        None, description="Only for a correction, which needs one. The first result has none"
    )


class EpsResultIn(_ResultIn):
    question: Literal[Question.EPS_BEAT]
    reported_eps: Eps
    eps_basis: EpsBasis
    currency: Currency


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
    status: RunStatus
    error: str | None
    started_at: datetime
    finished_at: datetime | None
    budget_usd: Plain
    spent_usd: Plain
