from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from stockme.markets import MarketPrice, MarketStatus, is_thin
from stockme.models import EpsBasis

# The same as in schemas.py, which imports this file.
Plain = Annotated[Decimal, PlainSerializer(lambda value: f"{value:f}", return_type=str)]


class MarketOut(BaseModel):
    """What Polymarket thought of the same question right after the lock."""

    model_config = ConfigDict(from_attributes=True)

    status: MarketStatus | Literal["fetching", "not_asked"] = Field(
        description="saved: there is a price. fetching: ask again in a moment. not_asked: "
        "nothing was stored, as for lineups of free models. The others say why there is "
        "no price: not_covered, no_market, other_question, closed, no_trades, failed"
    )
    price: Plain | None = Field(default=None, description="The market's chance of a yes")
    bid: Plain | None = None
    ask: Plain | None = None
    volume: Plain | None = Field(default=None, description="US dollars traded so far")
    liquidity: Plain | None = Field(default=None, description="US dollars on offer")
    thin: bool | None = Field(
        default=None, description="True if there is so little trading that the price means little"
    )
    url: str | None = None
    question: str | None = None
    eps: Decimal | None = Field(default=None, description="The figure that the market asks about")
    eps_basis: EpsBasis | None = None
    day: date | None = Field(
        default=None,
        exclude_if=lambda day: day is None,
        description="Only there for closes_above: the day that the market is about",
    )
    level: Decimal | None = Field(
        default=None,
        exclude_if=lambda level: level is None,
        description="Only there for closes_above: the level that it asks about",
    )
    fetched_at: datetime | None = None


def show_market(row: MarketPrice | None, *, working: bool) -> MarketOut:
    if row is None:
        return MarketOut(status="fetching" if working else "not_asked")
    shown = MarketOut.model_validate(row)
    shown.thin = is_thin(row) if row.status == MarketStatus.SAVED else None
    return shown
