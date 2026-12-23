from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

from stockme.models import Country, EpsBasis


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


Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    AfterValidator(storable_text),
]
ReportAt = Annotated[AwareDatetime, BeforeValidator(written_date), AfterValidator(plausible_date)]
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
Currency = Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z]{3}$")]
Eps = Annotated[Decimal, Field(max_digits=14, decimal_places=4)]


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


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period: Period = Field(examples=["2027-Q1"])
    report_at: ReportAt
    eps_estimate: Eps | None = None
    eps_basis: EpsBasis
    currency: Currency


class EventPatch(BaseModel):
    """Only the fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    report_at: ReportAt | None = None
    eps_estimate: Eps | None = None

    @field_validator("report_at")
    @classmethod
    def report_at_stays_set(cls, value: datetime | None) -> datetime | None:
        if value is None:
            raise ValueError("report_at cannot be removed")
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


class Health(BaseModel):
    status: str
    database: str
