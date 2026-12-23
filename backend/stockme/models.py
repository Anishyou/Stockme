from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from stockme.db import Base


class Country(StrEnum):
    US = "US"
    DE = "DE"


class EpsBasis(StrEnum):
    """Which earnings-per-share figure an estimate and its result refer to."""

    GAAP = "gaap"
    IFRS = "ifrs"
    ADJUSTED = "adjusted"


HOME_INDEX = {Country.US: "S&P 500", Country.DE: "DAX"}


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (
        UniqueConstraint("country", "ticker", name="uq_companies_country_ticker"),
        CheckConstraint("country IN ('US', 'DE')", name="country"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    ticker: Mapped[str] = mapped_column(String(12))
    country: Mapped[str] = mapped_column(String(2))
    isin: Mapped[str | None] = mapped_column(String(12), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    events: Mapped[list["EarningsEvent"]] = relationship(back_populates="company")

    @property
    def home_index(self) -> str:
        return HOME_INDEX[Country(self.country)]


class EarningsEvent(Base):
    __tablename__ = "earnings_events"
    __table_args__ = (
        UniqueConstraint("company_id", "period", name="uq_earnings_events_company_period"),
        CheckConstraint("eps_basis IN ('gaap', 'ifrs', 'adjusted')", name="eps_basis"),
        Index("ix_earnings_events_report_at", "report_at"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    period: Mapped[str] = mapped_column(String(7))
    report_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    eps_estimate: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    eps_basis: Mapped[str] = mapped_column(String(10))
    currency: Mapped[str] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    company: Mapped[Company] = relationship(back_populates="events")
