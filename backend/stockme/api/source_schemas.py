from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from stockme.api.schemas import RunOut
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
