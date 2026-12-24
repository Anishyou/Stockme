"""What Polymarket sends, and how a price is read from it. The same for every kind of question."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    Json,
    StringConstraints,
    ValidationError,
    model_validator,
)

from stockme.markets.models import MarketStatus

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Found:
    """The columns of MarketPrice."""

    status: MarketStatus
    price: Decimal | None = None
    bid: Decimal | None = None
    ask: Decimal | None = None
    volume: Decimal | None = None
    liquidity: Decimal | None = None
    url: str | None = None
    question: str | None = None
    eps: Decimal | None = None
    eps_basis: str | None = None
    day: date | None = None
    level: Decimal | None = None


Chance = Annotated[Decimal, Field(ge=0, le=1)]
Dollars = Annotated[Decimal, Field(ge=0, lt=10**12)]


class Market(BaseModel):
    question: Annotated[str, StringConstraints(max_length=500, pattern=r"^[^\x00]+$")]
    description: str
    outcomes: Json[list[str]]
    prices: Json[list[Chance]] = Field(alias="outcomePrices")
    bid: Chance | None = Field(default=None, alias="bestBid")
    ask: Chance | None = Field(default=None, alias="bestAsk")
    volume: Dollars | None = None
    last_trade: Chance | None = Field(default=None, alias="lastTradePrice")
    liquidity: Dollars | None = None
    active: bool
    closed: bool
    trading: bool = Field(alias="acceptingOrders")

    @model_validator(mode="after")
    def asks_yes_or_no(self) -> "Market":
        if sorted(self.outcomes) != ["No", "Yes"] or len(self.prices) != 2:
            raise ValueError("not a question of yes or no")
        return self


class Page(BaseModel):
    """What Polymarket calls an event: a page with one or more markets."""

    slug: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,300}$")]
    title: str
    expected_at: AwareDatetime | None = Field(default=None, alias="endDate")
    markets: list[Market]

    @property
    def url(self) -> str:
        return f"https://polymarket.com/event/{self.slug}"


class Answer(BaseModel):
    events: list[dict[str, Any]]


def read_page(raw: dict[str, Any]) -> Page | None:
    """None if it has another form than we know."""
    try:
        return Page.model_validate(raw)
    except ValidationError as problem:
        # One odd entry must not hide a good one. Its content stays out of the log.
        log.warning("Polymarket sent an entry with %s unknown parts", problem.error_count())
        return None


def read_price(market: Market, same: Found) -> Found:
    """The price of a market that asks the same question, or why it has none that counts.
    `same` says which market that is."""

    def none(status: MarketStatus) -> Found:
        return replace(same, status=status)

    if market.closed or not market.active or not market.trading:
        return none(MarketStatus.CLOSED)
    # Until somebody trades, Polymarket often leaves the volume out.
    if market.volume == 0 or (market.volume is None and not market.last_trade):
        return none(MarketStatus.NO_TRADES)
    if market.volume is None:
        log.warning("Polymarket sent a market with trades but without its volume")
        return none(MarketStatus.FAILED)
    return replace(
        same,
        status=MarketStatus.SAVED,
        price=market.prices[market.outcomes.index("Yes")],
        bid=market.bid,
        ask=market.ask,
        volume=market.volume,
        liquidity=market.liquidity,
    )


CLOSENESS = {
    MarketStatus.OTHER_QUESTION: 0,
    MarketStatus.FAILED: 1,
    MarketStatus.CLOSED: 2,
    MarketStatus.NO_TRADES: 3,
    MarketStatus.SAVED: 4,
}


def closest(results: Sequence[Found]) -> Found:
    if not results:
        return Found(MarketStatus.NO_MARKET)
    # Should two of them ask the very same question, the one with more trading knows
    # more. If none has a price, the one that came closest gives the reason.
    return max(results, key=lambda found: (CLOSENESS[found.status], found.volume or 0))
