from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    FetchedValue,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    String,
    Text,
    cast,
    func,
)
from sqlalchemy import UniqueConstraint as Unique
from sqlalchemy.orm import Mapped, mapped_column

from stockme.db import Base
from stockme.models import one_of

# By the database's clock, like everything that depends on time.
TODAY = cast(func.timezone("UTC", func.clock_timestamp()), Date)


class Kind(StrEnum):
    FILING = "filing"
    NEWS = "news"


class SourceDocument(Base):
    """One version of one item, as agents may read it. Triggers refuse any change.

    The first version is dated when the source published it, a later one when it was
    fetched: nobody knows since when the text has been different.
    """

    __tablename__ = "source_documents"
    __table_args__ = (
        Unique("company_id", "source", "source_id", "version", name="uq_source_documents_version"),
        one_of("kind", Kind),
        CheckConstraint(
            "version = 1 OR (version > 1 AND published_at = fetched_at)", name="edit_date"
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    source: Mapped[str] = mapped_column(String(40))
    source_id: Mapped[str] = mapped_column(String(200))
    version: Mapped[int]
    kind: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(300))
    url: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CollectedDay(Base):
    """A source was collected for a company without an error on this day (UTC)."""

    __tablename__ = "collected_days"

    source: Mapped[str] = mapped_column(String(40), primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)


class EstimateSnapshot(Base):
    """What an earnings calendar said about one report. Triggers refuse any change.

    One row for each company, period and day (UTC), and another one only if the calendar
    changed within the day. The values are as the source gave them.
    """

    __tablename__ = "estimate_snapshots"
    __table_args__ = (
        Unique(
            "company_id", "source", "period", "day", "number", name="uq_estimate_snapshots_number"
        ),
        CheckConstraint("hour IN ('bmo', 'amc', 'dmh')", name="hour"),
        *(
            CheckConstraint(
                f"'{value}' NOT IN (eps_estimate, eps_actual, revenue_estimate, revenue_actual)",
                name=name,
            )
            for name, value in (
                ("nan", "NaN"),
                ("infinity", "Infinity"),
                ("minus_infinity", "-Infinity"),
            )
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    source: Mapped[str] = mapped_column(String(40))
    period: Mapped[str] = mapped_column(String(7))
    # These three are set by a trigger, whatever the insert says.
    day: Mapped[date] = mapped_column(server_default=FetchedValue())
    number: Mapped[int] = mapped_column(server_default=FetchedValue())
    taken_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    report_date: Mapped[date]
    hour: Mapped[str | None] = mapped_column(String(3))
    eps_estimate: Mapped[Decimal | None] = mapped_column(Numeric)
    eps_actual: Mapped[Decimal | None] = mapped_column(Numeric)
    revenue_estimate: Mapped[Decimal | None] = mapped_column(Numeric)
    revenue_actual: Mapped[Decimal | None] = mapped_column(Numeric)


class RequestState(StrEnum):
    OPEN = "open"  # Sent, but nobody knows what came of it. So it counts.
    ANSWERED = "answered"
    REFUSED = "refused"  # Or a useless answer. Asking again on this day makes no sense.
    FAILED = "failed"  # A later try can succeed.
    USED_UP = "used_up"  # The source itself says that no calls are left.


class CountedRequest(Base):
    """One request to a source that only allows so many calls a day.

    Written before it is sent, so that a restart cannot forget it.
    """

    __tablename__ = "counted_requests"
    __table_args__ = (
        one_of("state", RequestState),
        CheckConstraint("calls >= 0", name="calls"),
        Index("ix_counted_requests_provider_day", "provider", "day"),
        Index("ix_counted_requests_company_id", "company_id", "purpose"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(String(20))
    purpose: Mapped[str] = mapped_column(String(20))
    symbol: Mapped[str] = mapped_column(String(30))
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"))  # None: an index.
    day: Mapped[date]
    calls: Mapped[int]
    state: Mapped[str] = mapped_column(String(10))
    asked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
