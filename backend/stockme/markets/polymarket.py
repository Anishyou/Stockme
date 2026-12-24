"""Finds the market on Polymarket that asks the same question as a forecast.

Read-only and without a key: https://docs.polymarket.com. How its earnings markets
look, and every rule below, is explained in docs/specs/014-market-prices.md. The rules
for questions about the share price are in close_markets.py.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import ROUND_FLOOR, Decimal
from typing import Any

from stockme.markets.answers import Answer, Found, Market, Page, closest, read_page, read_price
from stockme.markets.close_markets import AskedClose, OpenQuestion, choose_close, list_open
from stockme.markets.models import MarketStatus
from stockme.models import Country, EpsBasis
from stockme.sources import Http

HOST = "gamma-api.polymarket.com"
PAUSE = 0.2  # Seconds between two requests.

# Between the report time in the forecast and the one the market expects. Two reports
# of one company are at least 60 days apart, so this cannot reach another one.
NEAR = timedelta(days=14)
# Between the day that a price question is about and the end that its page names.
AROUND_DAY = timedelta(days=5)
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
        return choose(Answer.model_validate(answer).events, asked)

    async def look_up_close(self, asked: AskedClose) -> Found:
        """The same for a question about the share price."""
        if asked.country != Country.US or asked.currency != "USD":
            return Found(MarketStatus.NOT_COVERED)
        day = datetime.combine(asked.day, time(), UTC)
        pages = await self._close_pages(
            asked.ticker,
            {"end_date_min": _moment(day - AROUND_DAY), "end_date_max": _moment(day + AROUND_DAY)},
        )
        return choose_close(pages, asked)

    async def open_questions(self, ticker: str, now: datetime) -> list[OpenQuestion]:
        """What is asked about the closes of a US share now, without any price."""
        # The end that a page names can lie before the day it is about, see close_markets.py.
        since = _moment(now - timedelta(days=2))
        return list_open(
            await self._close_pages(ticker, {"end_date_min": since, "closed": "false"}), ticker
        )

    async def _close_pages(self, ticker: str, limits: dict[str, str]) -> list[dict[str, Any]]:
        answer = await self._site.json(
            f"https://{HOST}/events/keyset",
            {"tag_slug": "multi-strikes", "title_search": f"({ticker})", "limit": "100", **limits},
        )
        return Answer.model_validate(answer).events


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
    return closest(results)


def _read(raw: dict[str, Any], asked: Asked) -> list[Found]:
    event = read_page(raw)
    if event is None:
        return [Found(MarketStatus.FAILED)]
    if event.expected_at is None or abs(event.expected_at - asked.report_at) > NEAR:
        return []
    due = event.expected_at <= asked.locked_at
    return [_judge(event, market, asked, due=due) for market in event.markets]


def _judge(event: Page, market: Market, asked: Asked, *, due: bool) -> Found:
    url = event.url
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
    if due:
        return none(MarketStatus.CLOSED)
    return read_price(market, none(MarketStatus.SAVED))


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
