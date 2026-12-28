from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    HttpUrl,
    PlainSerializer,
    StringConstraints,
    field_validator,
    model_validator,
)

from stockme.api.market_schemas import MarketOut
from stockme.lab.counting import Call, LeftOut
from stockme.models import (
    AgentState,
    ChangeKind,
    Country,
    Direction,
    EpsBasis,
    Horizon,
    LevelKind,
    Question,
    ReportMark,
    Role,
    RunStatus,
    SubjectKind,
)
from stockme.providers import PROVIDERS, split_model


def storable_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("contains a NUL character, which Postgres cannot store")
    return value


def written_date(value: object) -> object:
    """A bare number would silently be read as seconds since 1970."""
    if isinstance(value, int | float) or (isinstance(value, str) and value.strip().isdecimal()):
        raise ValueError("write the date and time, such as 2027-04-22T07:00:00+02:00")
    return value


def plausible_date(value: datetime) -> datetime:
    """Far-off years pass into Postgres but cannot be read back."""
    if not 2000 <= value.year <= 2100:
        raise ValueError("the year must be between 2000 and 2100")
    return value


# In which companies report and shares are quoted. A slip such as "EUT" would be found only when
# the result does not match, and then it is too late to change it.
CURRENCIES = (
    "AED ARS AUD BRL CAD CHF CLP CNY COP CZK DKK EGP EUR GBP HKD HUF IDR ILS INR ISK JPY KRW "
    "KWD MXN MYR NOK NZD PEN PHP PLN QAR RON SAR SEK SGD THB TRY TWD USD VND ZAR"
)


def known_currency(code: str) -> str:
    if code not in CURRENCIES.split():
        raise ValueError(f"{code} is not a currency that this app knows. Such as EUR or USD")
    return code


def known_provider(model: str) -> str:
    names = sorted(provider.name for provider in PROVIDERS)
    if split_model(model)[0] not in names:
        raise ValueError(f"the provider must be one of: {', '.join(names)}")
    return model


Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    AfterValidator(storable_text),
]
Moment = Annotated[AwareDatetime, BeforeValidator(written_date), AfterValidator(plausible_date)]
Ticker = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9.\-]{1,12}$")
]
Isin = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z]{2}[A-Za-z0-9]{9}[0-9]$"
    ),
]
Period = Annotated[str, StringConstraints(pattern=r"^20[0-9]{2}-(Q[1-4]|H[12]|FY)$")]
CurrencyCode = Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z]{3}$")]
Currency = Annotated[CurrencyCode, AfterValidator(known_currency)]
Eps = Annotated[Decimal, Field(max_digits=14, decimal_places=4)]
# Written out in full. Left alone, a zero with eight places becomes "0E-8".
Plain = Annotated[Decimal, PlainSerializer(lambda value: f"{value:f}", return_type=str)]
Model = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z0-9]+:[A-Za-z0-9._:/@\-]+$", max_length=200),
    AfterValidator(known_provider),
]


class CompanyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    ticker: Ticker
    country: Country
    isin: Isin | None = None


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    ticker: str
    country: Country
    isin: str | None
    home_index: str


class CompanyListed(CompanyOut):
    can_ask_share: bool = Field(
        description="Whether a closing price is known that is new enough to ask about its share"
    )


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period: Period = Field(examples=["2027-Q1"])
    report_at: Moment
    eps_estimate: Eps | None = None
    eps_basis: EpsBasis
    currency: Currency


class EventPatch(BaseModel):
    """Only the fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    report_at: Moment | None = None
    eps_estimate: Eps | None = None
    eps_basis: EpsBasis | None = Field(None, description="Only before the first run or result")
    currency: Currency | None = Field(None, description="Only before the first run or result")
    refused_source_time: Moment | None = Field(
        None,
        description="Keeps our report time against the source. It has to be `report_at` of "
        "`earlier_report` as it is now. Forecasts locked after it count again, unless the source "
        "names yet another time. Null takes the refusal back",
    )

    @field_validator("report_at", "eps_basis", "currency")
    @classmethod
    def stays_set[T](cls, value: T | None) -> T:
        if value is None:
            raise ValueError("this cannot be removed")
        return value


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company: CompanyOut
    period: str
    report_at: datetime
    eps_estimate: Decimal | None
    eps_basis: EpsBasis
    currency: str
    report_at_follows_source: bool = Field(description="False once the owner has set it")
    eps_estimate_follows_source: bool = Field(description="False once the owner has set it")


class LineupAgentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role
    model: Model = Field(examples=["openrouter:vendor/model", "fake:steady"])


def has_a_judge(agents: list[LineupAgentIn]) -> list[LineupAgentIn]:
    if all(agent.role is not Role.JUDGE for agent in agents):
        raise ValueError("a team needs at least one judge")
    return agents


Agents = Annotated[list[LineupAgentIn], AfterValidator(has_a_judge)]


class ClaudeTeamOut(BaseModel):
    connected: bool = Field(description="Whether a key of Anthropic is set. Nobody has tried it")
    models: dict[Role, list[str]] = Field(
        description="For the agents of each role. Several of a role take them in turn"
    )


class LineupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    agents: Agents


class LineupAgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    role: Role
    model: str


class InstructionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    agent: str = Field(description="A role, or `team` for all of it", examples=["judge", "team"])
    text: str = Field(description="Word for word as it stands in the prompt")


class MadeFromOut(BaseModel):
    """For a new version of a saved team: the same agents with one more instruction."""

    model_config = ConfigDict(from_attributes=True)

    lineup_id: int = Field(description="Of the team that it was made from")
    lineup_name: str
    instructions: list[InstructionOut] = Field(
        description="All that the owner adds to the prompts of this team. The last one is what the "
        "two teams differ in, and the others are those of the old team"
    )
    expected_effect: str = Field(description="As the owner wrote it down before the test")
    look_back_id: int = Field(description="Whose idea it was")
    saved_at: datetime


MADE_FROM = "Null for a team without an instruction of the owner"


class LineupOut(BaseModel):
    id: int
    name: str
    created_at: datetime
    agents: list[LineupAgentOut]
    made_from: MadeFromOut | None = Field(description=MADE_FROM)
    dropped: bool = Field(
        description="The owner dropped it at the end of its test. It can still be used, but no "
        "page suggests it"
    )


SavedLineup = Annotated[
    int | None,
    Field(
        ge=1,
        le=2**31 - 1,
        description="The number of the saved team that these agents are. Only this way its "
        "instructions count. It is refused if that team has other agents",
    ),
]


class DocumentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=300),
        AfterValidator(storable_text),
    ]
    url: HttpUrl
    published_at: Moment
    text: Annotated[
        str, StringConstraints(min_length=1, max_length=1_000_000), AfterValidator(storable_text)
    ]


DocumentsOfRun = Annotated[
    int,
    Field(
        ge=1,
        le=2**31 - 1,
        description="The number of a run about the same report or price question that has locked. "
        "This one then reads exactly what that one read, and nothing that came later. For one "
        "model alone and for the test of a new version, which only count if both knew the same",
    ),
]


def reads_one_or_the_other(own: Sequence[BaseModel] | None, of_run: int | None) -> None:
    """For everything that takes both, so that neither is passed over without a word"""
    if own and of_run is not None:
        raise ValueError("a run gets its own documents or those of another run, not both")


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lineup_id: int
    documents: list[DocumentIn] | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Without it, the run gets the stored documents of its company",
    )
    documents_of_run: DocumentsOfRun | None = None
    budget_usd: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=8)] | None = None
    confirm_unscored: bool = Field(
        default=False,
        description="Needed for a run that costs money and will not be scored, because this "
        "lineup has already locked a forecast there or is at work on one",
    )

    @model_validator(mode="after")
    def check_reading(self) -> Self:
        reads_one_or_the_other(self.documents, self.documents_of_run)
        return self


class DocumentOut(BaseModel):
    """Without its text, because this is polled."""

    model_config = ConfigDict(from_attributes=True)

    name: str
    title: str
    url: str
    published_at: datetime
    report: ReportMark | None = Field(
        default=None,
        description="Set if two reports of the company are compared: the newest one, or the one "
        "before it. The analysts do not get the earlier one",
    )


class PassageOut(BaseModel):
    text: str = Field(description="Found word for word in that document")
    document: str


class ChangeOut(BaseModel):
    """How the wording of a report differs from the one before it. At least one passage is there."""

    kind: ChangeKind
    direction: Direction = Field(description="For the company")
    before: PassageOut | None = Field(description="Null: the agent found nothing like it there")
    after: PassageOut | None = Field(description="Null: the agent did not find it any more")


class ClaimOut(BaseModel):
    text: str
    document: str
    change: ChangeOut | None = Field(
        default=None, description="Only of the agent that compares two reports"
    )


class RunAgentOut(LineupAgentOut):
    state: AgentState
    claims: list[ClaimOut]
    claims_dropped: int
    reason: str | None = Field(
        description="What a judge gives as reason, or why there was nothing to compare"
    )
    calls: int
    cost_usd: Plain


class VoteOut(BaseModel):
    agent: int = Field(description="The position of the judge in the lineup")
    yes: Plain
    no: Plain
    probability: Plain


class ScoringOut(BaseModel):
    """What became of a forecast, by the same rules as in the Lab. A correction of the result
    changes it. Either `answer` and `call` are set, or `not_scored_because`."""

    answer: bool | None = Field(
        description="True for yes: it beat the estimate of this forecast or the index, or the "
        "share closed above the level"
    )
    call: Call | None = Field(
        description="Whether our side was right. A median of exactly 0.5 is no_call"
    )
    not_scored_because: LeftOut | None = Field(
        description="not_first_run: its version locked an earlier one. locked_late: the report "
        "turned out to be before the lock. time_disputed: the calendar source says so, and the "
        "owner has not decided yet. not_reported_yet. result_missing: the report is out, "
        "but nobody recorded its result. does_not_match: the result has another basis, currency "
        "or index. For closes_above, the end of the day asked about stands for the report"
    )


class ForecastOut(BaseModel):
    question: Question
    median: Plain = Field(description="The forecast: the chance that the answer is yes")
    geometric_mean: Plain
    mean: Plain
    eps_estimate: Decimal | None
    eps_basis: EpsBasis | None = Field(description="Empty for closes_above")
    currency: str
    report_at: datetime = Field(
        description="It had to lock before this: the report time, or for closes_above the "
        "deadline of the question"
    )
    locked_at: datetime
    locked_in_time: bool = Field(
        description="False if the report time was later corrected to before the lock"
    )
    locked_during_trading: bool | None = Field(
        default=None,
        exclude_if=lambda during: during is None,
        description="Only for closes_above: whether the exchange was open at the lock. Then the "
        "Lab has no price-only forecast to compare it with",
    )
    index_name: str | None = Field(
        description="The home index at that time, which is the one to beat for beats_index"
    )
    scoring: ScoringOut | None = Field(
        description="Empty only if the run has no version, so that the Lab does not know it"
    )
    votes: list[VoteOut]
    statement: str = Field(description="Holds the salt, so keep it private until the report")
    digest: str = Field(description="SHA-256 of the statement as UTF-8")
    market: MarketOut | None = Field(
        default=None,
        description="Not for beats_index. It can still be fetching for some seconds after "
        "the run is done",
    )


VERSION = "The lineup and its prompts, as the Lab names it. Empty for very old runs without calls"


class AskedCloseOut(BaseModel):
    """Will the share close above the level on this day? None of it ever changes."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    day: date
    level: Decimal
    level_kind: LevelKind = Field(description="With last_close, the question is who goes up")
    last_close: Decimal = Field(description="The newest one when the question was asked")
    last_close_day: date = Field(description="The level counts in the shares of this day")
    currency: str
    horizon: Horizon = Field(
        description="By the trading days that still begin after the lock: week 3 to 9, month 10 "
        "to 30, quarter 31 to 70. Never scored together"
    )
    lock_before: datetime
    closes_at: datetime = Field(description="When the day asked about ends")
    created_at: datetime


class LeftOutBecause(StrEnum):
    """Why a run does not get a stored document."""

    TOO_LONG = "too_long"
    EARLIER_REPORT = "earlier_report"  # Its old figures could be taken for new ones.


class LeftOutDocument(BaseModel):
    title: str
    url: str
    published_at: datetime
    because: LeftOutBecause = Field(
        description="earlier_report: the report before the newest one, which only an agent that "
        "compares the two may read"
    )


class RunOut(BaseModel):
    id: int
    event_id: int = Field(description="Of the report, or of the price question. See kind")
    kind: SubjectKind = SubjectKind.EARNINGS
    price_question: AskedCloseOut | None = Field(
        default=None, description="What a run of the kind price is about"
    )
    lineup_id: int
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
    reserved_usd: Plain = Field(description="Set aside for the calls in flight")
    documents: list[DocumentOut]
    left_out: list[LeftOutDocument] | None = Field(
        description="Stored documents that this run did not get, and why. Empty as well if its "
        "documents came with the request or from another run, because then nothing was chosen. "
        "Null for runs from before this was kept"
    )
    agents: list[RunAgentOut]
    forecasts: list[ForecastOut]


class Health(BaseModel):
    status: str
    database: str
