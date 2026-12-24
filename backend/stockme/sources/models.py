from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Identity, String, Text, func
from sqlalchemy import UniqueConstraint as Unique
from sqlalchemy.orm import Mapped, mapped_column

from stockme.db import Base
from stockme.models import one_of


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
