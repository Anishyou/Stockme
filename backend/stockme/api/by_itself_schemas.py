from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from stockme.api.schemas import LineupOut, Plain
from stockme.by_itself.outlook import Unnoted
from stockme.forecasting.obstacles import BlockedBy
from stockme.models import NotStarted, RunStatus

LineupId = Annotated[int, Field(ge=1, le=2**31 - 1)]


class SwitchForecastsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_on: bool
    team: LineupId = Field(description="The number of a saved team")
    one_model: LineupId | None = Field(
        default=None,
        description="A saved team of a single judge without an instruction. It is asked the same "
        "with the same documents, right after the team",
    )
    at_most_usd: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=8)] | None = Field(
        default=None,
        description="What one run may cost at most, as the owner has seen it. Needed to switch it "
        "on, except if all models are fake. A dearer run waits for a new amount",
    )
    seen: LineupId | None = Field(
        default=None,
        description="The `number` of the switch as the page has read it. If it has been pressed "
        "since, it does not go on, so that nobody replaces a team without knowing. A page from "
        "before this field leaves it out, and can still switch off",
    )


class InTheWayOut(BaseModel):
    reason: NotStarted
    text: str
    agree_usd: Plain | None = Field(
        description="Only for dearer: with this amount, it would start by itself"
    )


class SubjectOut(BaseModel):
    company_id: int
    company: str
    subject_id: int | None = Field(
        description="The report or price question. Null as long as a price question is not asked"
    )
    period: str | None = Field(description="Of a report", examples=["2027-Q1"])
    lineup_id: int = Field(description="The number of the team, or of one model alone")
    one_model: bool = Field(description="Whether it is for one model alone, and not for the team")


class PlannedOut(SubjectOut):
    """One run that has not started yet."""

    report_at: datetime | None
    opens_at: datetime = Field(description="Once the news of the day are in as well, it starts")
    ends_at: datetime = Field(description="From then on it is too late")
    in_the_way: InTheWayOut | None = Field(description="Why it could not start at the last try")


class DiaryOut(SubjectOut):
    """One run that has started by itself, one that was missed, or one that the owner started
    and that ended without a forecast, because nothing starts by itself after it."""

    at: datetime = Field(description="When it started, or when it was too late")
    by_hand: bool = Field(description="Whether the owner started it")
    run_id: int | None = Field(description="Null if it was missed")
    status: RunStatus | None
    team: str = Field(description="Its name")
    made_up: bool = Field(description="Whether at least one of its agents is a fake one")
    missed_because: NotStarted | Unnoted | None
    text: str | None = Field(
        description="What was in the way at the last try, or why the run has failed"
    )
    try_until: datetime | None = Field(
        description="It has no forecast, and the owner has until then to start another run"
    )


class ForecastsByItselfOut(BaseModel):
    is_on: bool
    team: LineupOut | None = Field(description="The last one chosen. Null if none ever was")
    one_model: LineupOut | None
    number: int | None = Field(
        description="Of the last press of this switch. The next one names it as `seen`"
    )
    since: datetime | None = Field(
        description="When these agents were switched on. Nothing from before is taken up"
    )
    at_most_usd: Plain | None = Field(description="What the owner agreed that one run may cost")
    plan: list[PlannedOut] = Field(description="The one with the least time left comes first")
    diary: list[DiaryOut] = Field(description="Of the last five weeks, newest first")


class NoSwitchOut(BaseModel):
    """What keeps the switch from going on."""

    text: str
    code: BlockedBy


class ForecastsCostOut(BaseModel):
    """Worked out before there is anything to read, so it is rough. Null if nobody knows, which
    the refusal explains."""

    usual_usd: Plain | None = Field(description="One run of the team")
    one_model_usual_usd: Plain | None = Field(description="One run of one model alone")
    at_most_usd: Plain | None = Field(
        description="The most that one run can cost, of either. The owner agrees to this amount"
    )
    expected: int = Field(
        description="How many reports or price questions this would start on in the next 7 days"
    )
    due_now: bool = Field(description="Whether one of them could start at once")
    week_usual_usd: Plain | None = Field(description="All of these together")
    week_at_most_usd: Plain | None
    refusal: NoSwitchOut | None
