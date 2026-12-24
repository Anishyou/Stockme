from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from stockme.db import Base
from stockme.models import EpsBasis, one_of


class MarketStatus(StrEnum):
    """What came of looking for a price. Everything but SAVED is a reason for having none."""

    SAVED = "saved"
    NOT_COVERED = "not_covered"  # Such as German companies, which have no markets there.
    NO_MARKET = "no_market"
    OTHER_QUESTION = "other_question"  # About this report, but not provably the same question.
    CLOSED = "closed"
    NO_TRADES = "no_trades"  # It shows 50% until somebody trades, which means nothing.
    FAILED = "failed"  # No answer in time, or one that could not be read.


class MarketPrice(Base):
    """The market's price for the question of one locked forecast, or why there is none.

    Triggers refuse any change, and any row that does not belong to a forecast just locked.
    """

    __tablename__ = "market_prices"
    __table_args__ = (
        one_of("status", MarketStatus),
        one_of("eps_basis", EpsBasis),
        CheckConstraint(
            "CASE status WHEN 'saved' "
            "THEN num_nulls(price, volume, url, question) = 0 "
            "AND (num_nonnulls(eps, eps_basis), num_nonnulls(day, level)) IN ((2, 0), (0, 2)) "
            "ELSE num_nonnulls(price, bid, ask, volume, liquidity) = 0 END",
            name="complete",
        ),
        CheckConstraint(
            "price BETWEEN 0 AND 1 AND bid BETWEEN 0 AND 1 AND ask BETWEEN 0 AND 1 "
            "AND volume >= 0 AND liquidity >= 0 AND 'NaN' NOT IN (volume, liquidity, eps, level)",
            name="numbers",
        ),
    )

    forecast_id: Mapped[int] = mapped_column(ForeignKey("forecasts.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(20))
    # The chance of "yes": the middle between the best offers to buy and to sell.
    price: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    bid: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    ask: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    # In US dollars: what was traded so far, and what is on offer now.
    volume: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    liquidity: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    # Also kept for a market that was found but does not count.
    url: Mapped[str | None] = mapped_column(Text)
    question: Mapped[str | None] = mapped_column(Text)
    eps: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    eps_basis: Mapped[str | None] = mapped_column(String(10))
    # The same for a question about the share price.
    day: Mapped[date | None]
    level: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    # Set by a trigger from the database's clock, whatever the insert says.
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
