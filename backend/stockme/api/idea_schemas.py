"""New versions of a team, made from an idea, and the tests of them."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from stockme.api.chat import EstimateOut
from stockme.api.schemas import MADE_FROM, MadeFromOut
from stockme.forecasting.instructions import LONGEST, WHOLE_TEAM, one_plain_line
from stockme.models import Role, VersionDecision

OwnWords = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=LONGEST),
    AfterValidator(one_plain_line),
]


class NewVersionIn(BaseModel):
    """What stood on the screen when the owner pressed Save."""

    model_config = ConfigDict(extra="forbid")

    lineup_id: int = Field(ge=1, le=2**31 - 1, description="The team that gets the instruction")
    agent: Role | Literal["team"] = Field(
        description=f"Whose prompt it goes into. `{WHOLE_TEAM}` is every agent"
    )
    instruction: OwnWords = Field(description="One plain line. It is stored and used as it is")
    expected_effect: OwnWords = Field(
        description="What it should change, written down before the test. No agent reads it"
    )


class OtherVersionOut(BaseModel):
    """The other team of an open test, for a question that one of the two has answered."""

    lineup_id: int
    lineup_name: str
    made_from: MadeFromOut | None = Field(description=MADE_FROM)
    run_id: int | None = Field(
        description="Its run about the same question, if it has answered or is at work on it"
    )
    estimate: EstimateOut = Field(description="With the documents that the first one read")
    can_start: bool
    reason: str | None = Field(
        description="Why it cannot start, or why its answer does not count for the test"
    )


class VersionDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: VersionDecision = Field(description="open takes an earlier decision back")


class VersionDecisionOut(BaseModel):
    decision: VersionDecision
    decided_at: datetime
