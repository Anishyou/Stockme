from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from stockme.api.schemas import Plain, RunOut
from stockme.models import Country


class SourceOut(BaseModel):
    name: str
    usable: bool
    problem: str | None = Field(description="Why it is off", examples=["Set EXAMPLE_API_KEY"])
    daily: bool = Field(description="Collected once a day by itself")
    countries: list[Country]


class CollectedOut(BaseModel):
    """Either `new` or `error` is set. What was stored before an error stays."""

    model_config = ConfigDict(from_attributes=True)

    source: str
    new: int | None
    error: str | None


class LeftOutDocument(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    title: str
    url: str
    published_at: datetime


class RunStarted(RunOut):
    left_out: list[LeftOutDocument] = Field(
        description="Stored documents that this run does not get, because they are too long for it"
    )


class EstimateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: str
    period: str = Field(description="The company's own fiscal quarter")
    day: date = Field(description="The day (UTC) on which the source said this")
    number: int = Field(description="Above 1 if the source changed it within the day")
    taken_at: datetime
    report_date: date
    hour: str | None = Field(
        description="Before the market opens (bmo), after it closes (amc) or in between (dmh)"
    )
    eps_estimate: Plain | None
    eps_actual: Plain | None
    revenue_estimate: Plain | None
    revenue_actual: Plain | None
