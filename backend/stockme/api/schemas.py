from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

from stockme.models import Country, EpsBasis

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Ticker = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9.\-]{1,12}$")
]
Isin = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z]{2}[A-Za-z0-9]{9}\d$"
    ),
]
Period = Annotated[str, StringConstraints(pattern=r"^20\d{2}-(Q[1-4]|H[12]|FY)$")]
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
    report_at: AwareDatetime
    eps_estimate: Eps | None = None
    eps_basis: EpsBasis
    currency: Currency


class EventPatch(BaseModel):
    """Only the fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    report_at: AwareDatetime | None = None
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
