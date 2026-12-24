"""Polymarket's saved price as a forecast to compare ours with. Its error is the Brier score of
the price taken as a probability. Nothing here is loaded for a run, so no agent can see it."""

from collections.abc import Mapping
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.markets import MarketPrice, MarketStatus, is_thin
from stockme.models import Forecast, Question, Run


class NoPrice(StrEnum):
    """Why a forecast has no price that counts: those of MarketStatus, and three more."""

    # There is a price, but so little trading that it is nobody's opinion. The limits are in
    # markets/prices.py and were set before any result.
    THIN = "thin"
    NOT_ASKED = "not_asked"
    NEVER_ASKED_THERE = "never_asked_there"
    NOT_COVERED = "not_covered"
    NO_MARKET = "no_market"
    OTHER_QUESTION = "other_question"
    CLOSED = "closed"
    NO_TRADES = "no_trades"
    FAILED = "failed"


WHY_NO_PRICE: Mapping[NoPrice, str] = {
    NoPrice.THIN: "Few people trade this on Polymarket, so its price says little and does not "
    "count",
    NoPrice.NOT_ASKED: "No price of Polymarket was looked up when the forecast locked. Test runs "
    "with fake agents never do that",
    NoPrice.NEVER_ASKED_THERE: "Polymarket does not ask whether a share beats its index",
    NoPrice.NOT_COVERED: "Polymarket only asks about US companies, in US dollars, and about "
    "single quarters",
    NoPrice.NO_MARKET: "Polymarket had no market for this when the forecast locked",
    NoPrice.OTHER_QUESTION: "Polymarket asked something similar, but not exactly the same",
    NoPrice.CLOSED: "The market on Polymarket was closed already when the forecast locked",
    NoPrice.NO_TRADES: "Nobody had traded this on Polymarket yet, so there was no price",
    NoPrice.FAILED: "Polymarket could not be read when the forecast locked",
}


def why_no_price(question: Question, reason: NoPrice) -> str:
    """Without a full stop, for a table and for a sentence."""
    if question is Question.CLOSES_ABOVE and reason is NoPrice.NOT_COVERED:
        return "Polymarket only asks about the shares of US companies, in US dollars"
    return WHY_NO_PRICE[reason]


def price_that_counts(question: Question, saved: MarketPrice | None) -> Decimal | NoPrice:
    """The one rule for the Lab and for the page of a question."""
    if question is Question.BEATS_INDEX:
        return NoPrice.NEVER_ASKED_THERE
    if saved is None:
        return NoPrice.NOT_ASKED
    if saved.status != MarketStatus.SAVED or saved.price is None:
        return NoPrice(saved.status)
    return NoPrice.THIN if is_thin(saved) else saved.price


async def load_market_prices(
    session: AsyncSession, chosen: ColumnElement[bool]
) -> dict[int, MarketPrice]:
    """By forecast."""
    rows = await session.scalars(
        select(MarketPrice)
        .join(Forecast, Forecast.id == MarketPrice.forecast_id)
        .join(Run, Run.id == Forecast.run_id)
        .where(chosen)
    )
    return {row.forecast_id: row for row in rows}
