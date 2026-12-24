"""Finds the market on Polymarket that asks the same question as a forecast.

Read-only and without a key: https://docs.polymarket.com. How its earnings markets
look, and every rule below, is explained in docs/specs/014-market-prices.md.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_FLOOR, Decimal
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
from stockme.models import Country, EpsBasis
from stockme.sources import Http

log = logging.getLogger(__name__)

HOST = "gamma-api.polymarket.com"
PAUSE = 0.2  # Seconds between two requests.

# Between the report time in the forecast and the one the market expects. Two reports
# of one company are at least 60 days apart, so this cannot reach another one.
NEAR = timedelta(days=14)
CENT = Decimal("0.01")

# The figure has at most 9 characters before the point. A longer one is no EPS, and it
# would be too much for the table.
RULE = re.compile(
    r'will resolve to ["“]Yes["”] if [^\n]{1,200}? reports (GAAP|non-GAAP) EPS greater than '
    r"\$(-?[0-9][0-9,]{0,8}(?:\.[0-9]{1,4})?) for the relevant quarter in its next quarterly "
    r"earnings release"
)
# Any wording that could be one more rule, such as in an update added below the first.
RULE_LIKE = re.compile(r'greater than|resolves? to ["“]?yes', re.IGNORECASE)
IN_BRACKETS = re.compile(r"\(([^()]*)\)")
BASES = {"GAAP": EpsBasis.GAAP, "non-GAAP": EpsBasis.ADJUSTED}
# Without "FY", which counts in the company's own years. Ours do not say which they are.
NAMED_QUARTER = re.compile(r"\bQ([1-4]) (20[0-9]{2})\b")


@dataclass(frozen=True)
class Asked:
    """The question of a forecast, as it was locked."""

    ticker: str
    country: str
    period: str
    eps_estimate: Decimal
    eps_basis: str
    currency: str
    report_at: datetime
    locked_at: datetime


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


Chance = Annotated[Decimal, Field(ge=0, le=1)]
Dollars = Annotated[Decimal, Field(ge=0, lt=10**12)]


class _Market(BaseModel):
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
    def asks_yes_or_no(self) -> "_Market":
        if sorted(self.outcomes) != ["No", "Yes"] or len(self.prices) != 2:
            raise ValueError("not a question of yes or no")
        return self


class _Event(BaseModel):
    """What Polymarket calls an event: a page with one or more markets."""

    slug: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,300}$")]
    title: str
    expected_at: AwareDatetime | None = Field(default=None, alias="endDate")
    markets: list[_Market]


class _Answer(BaseModel):
    events: list[dict[str, Any]]


class Polymarket:
    def __init__(self, http: Http) -> None:
        self._site = http.only({HOST: PAUSE})

    async def look_up(self, asked: Asked) -> Found:
        """Raises SourceError or ValueError when there is no answer that can be read."""
        if not is_covered(asked):
            return Found(MarketStatus.NOT_COVERED)
        answer = await self._site.json(
            f"https://{HOST}/events/keyset",
            {
                "tag_slug": "earnings",
                "title_search": f"({asked.ticker})",
                "end_date_min": _moment(asked.report_at - NEAR),
                "end_date_max": _moment(asked.report_at + NEAR),
                "limit": "20",
            },
        )
        return choose(_Answer.model_validate(answer).events, asked)


def is_covered(asked: Asked) -> bool:
    """These markets are about quarterly reports of shares traded in the US, in dollars.

    The country matters most: tickers of German companies belong to others there.
    DTE is Deutsche Telekom in Germany and an energy company in the US.
    """
    return (
        asked.country == Country.US
        and asked.currency == "USD"
        and re.fullmatch(r"20[0-9]{2}-Q[1-4]", asked.period) is not None
    )


def choose(events: Sequence[dict[str, Any]], asked: Asked) -> Found:
    """The search has filtered already. It is not trusted with that, so all is checked again."""
    results = [
        found
        for event in events
        if f"({asked.ticker})" in str(event.get("title"))
        for found in _read(event, asked)
    ]
    if not results:
        return Found(MarketStatus.NO_MARKET)
    # Should two of them ask the very same question, the one with more trading knows
    # more. If none has a price, the one that came closest gives the reason.
    return max(results, key=lambda found: (CLOSENESS[found.status], found.volume or 0))


CLOSENESS = {
    MarketStatus.OTHER_QUESTION: 0,
    MarketStatus.FAILED: 1,
    MarketStatus.CLOSED: 2,
    MarketStatus.NO_TRADES: 3,
    MarketStatus.SAVED: 4,
}


def _read(raw: dict[str, Any], asked: Asked) -> list[Found]:
    try:
        event = _Event.model_validate(raw)
    except ValidationError as problem:
        # One odd entry must not hide a good one. Its content stays out of the log.
        log.warning("Polymarket sent an entry with %s unknown parts", problem.error_count())
        return [Found(MarketStatus.FAILED)]
    if event.expected_at is None or abs(event.expected_at - asked.report_at) > NEAR:
        return []
    due = event.expected_at <= asked.locked_at
    return [_judge(event, market, asked, due=due) for market in event.markets]


def _judge(event: _Event, market: _Market, asked: Asked, *, due: bool) -> Found:
    url = f"https://polymarket.com/event/{event.slug}"
    rule = RULE.search(market.description)
    # A wrong price could never be corrected, so there must be one rule and no second one,
    # which counts twice here: "resolve to Yes" and "greater than".
    if rule is None or len(RULE_LIKE.findall(market.description)) != 2:
        return Found(MarketStatus.OTHER_QUESTION, url=url, question=market.question)
    eps, basis = Decimal(rule[2].replace(",", "")), BASES[rule[1]]

    def none(status: MarketStatus) -> Found:
        return Found(status, url=url, question=market.question, eps=eps, eps_basis=basis)

    quarter = NAMED_QUARTER.search(event.title)
    if (
        IN_BRACKETS.findall(event.title) != [asked.ticker]  # Two companies, or a remark.
        or basis != asked.eps_basis
        or not same_figure(eps, asked.eps_estimate)
        or (quarter and f"{quarter[2]}-Q{quarter[1]}" != asked.period)
    ):
        return none(MarketStatus.OTHER_QUESTION)
    # A market can stay open for weeks after the report. From the time at which it
    # expects one, its price may already know the result.
    if market.closed or not market.active or not market.trading or due:
        return none(MarketStatus.CLOSED)
    # Until somebody trades, Polymarket often leaves the volume out.
    if market.volume == 0 or (market.volume is None and not market.last_trade):
        return none(MarketStatus.NO_TRADES)
    if market.volume is None:
        log.warning("Polymarket sent a market with trades but without its volume")
        return none(MarketStatus.FAILED)
    return Found(
        MarketStatus.SAVED,
        price=market.prices[market.outcomes.index("Yes")],
        bid=market.bid,
        ask=market.ask,
        volume=market.volume,
        liquidity=market.liquidity,
        url=url,
        question=market.question,
        eps=eps,
        eps_basis=basis,
    )


def same_figure(eps: Decimal, estimate: Decimal) -> bool:
    """Whether "above eps" and "above the estimate" have the same answer for every result.

    Companies report whole cents. Above 1.4532 therefore means 1.46 or more, which is
    exactly "above 1.45". But an estimate of 1.4582 is not the same as a market at 1.46:
    a result of 1.46 beats the estimate and not the market. So the part below a cent is
    cut off and never rounded up.
    """
    return eps.quantize(CENT, ROUND_FLOOR) == estimate.quantize(CENT, ROUND_FLOOR)


def _moment(at: datetime) -> str:
    # With "+00:00" in place of the Z, Polymarket refuses the request.
    return f"{at.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"
