"""Which market on Polymarket asks the same question about a closing price.

There is one page for each share and day, with a market for each level. How they look and
the reason for every rule are in docs/specs/022-price-questions.md.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from stockme.markets.answers import Found, Market, Page, closest, read_page, read_price
from stockme.markets.models import MarketStatus
from stockme.models import Country
from stockme.questions.calendar import EXCHANGES, OutsideCalendar

NEW_YORK = EXCHANGES[Country.US]
MONTHS = [
    *("January", "February", "March", "April", "May", "June", "July"),
    *("August", "September", "October", "November", "December"),
]
SHARE = r"[^()\n]{1,100} \((?P<share>[A-Z0-9.\-]{1,12})\)"
LEVEL = r"\$(?P<level>[0-9][0-9,]{0,8}(?:\.[0-9]{1,4})?)"
MONTH = f"(?P<month>{'|'.join(MONTHS)})"
DAY = "(?P<day>[0-9]{1,2})"
YEAR = "(?P<year>20[0-9]{2})"


class Form:
    """One way in which they ask. The title says which it is, and the rules have to begin with
    exactly these two paragraphs, or it may be another question."""

    def __init__(self, title: str, question: str, moment: str) -> None:
        self.title = re.compile(title)
        self.question = re.compile(question)
        self.rules = re.compile(
            rf'This market will resolve to "Yes" if the Close price for {SHARE} on {moment} '
            r'is higher than the listed price\. Otherwise, this market will resolve to "No\."\n\n'
            r"If the two specified prices are exactly equal, this market will resolve to "
            r'"No"\.\n'
        )


END_OF_MONTH = Form(
    rf"Will {SHARE} close above ___ end of {MONTH}\?",
    rf"Will {SHARE} close above {LEVEL} end of {MONTH}\?",
    rf"the final trading day of {MONTH} {YEAR}",
)
END_OF_WEEK = Form(
    rf"Will {SHARE} finish week of {MONTH} {DAY} above ?___\?",
    rf"Will {SHARE} finish week of {MONTH} {DAY} above {LEVEL}\?",
    r"the final day of trading of the week specified in the title \(normally Friday\)",
)
ONE_DAY = Form(
    rf"{SHARE} closes above ___ on {MONTH} {DAY}\?",
    rf"Will {SHARE} close above {LEVEL} on {MONTH} {DAY}\?",
    rf"{MONTH} {DAY}, {YEAR}",
)
FORMS = (END_OF_MONTH, END_OF_WEEK, ONE_DAY)
# Any wording that could be one more rule, such as in an update added below the first.
RULE_LIKE = re.compile(r'higher than|resolves? to ["“]?yes', re.IGNORECASE)
# The end that a page names can be wrong by a day in weeks with a holiday.
NEAR = timedelta(days=5)


@dataclass(frozen=True)
class AskedClose:
    """The question of a forecast, as it was locked."""

    ticker: str
    country: str
    currency: str
    day: date
    level: Decimal


@dataclass(frozen=True)
class OpenQuestion:
    """Without any price, so that nobody can see one before a forecast is locked."""

    day: date
    level: Decimal
    question: str
    traded: bool


@dataclass(frozen=True)
class _Asks:
    """What one market asks. `known_rules` is false if its rules could mean something else."""

    page: Page
    market: Market
    level: Decimal
    day: date
    known_rules: bool


def choose_close(pages: Sequence[dict[str, Any]], asked: AskedClose) -> Found:
    results = []
    for raw in pages:
        for one in _read(raw, asked.ticker):
            if isinstance(one, Found):
                results.append(one)
            elif (one.day, one.level) == (asked.day, asked.level):
                same = Found(
                    MarketStatus.OTHER_QUESTION,
                    url=one.page.url,
                    question=one.market.question,
                    day=one.day,
                    level=one.level,
                )
                results.append(read_price(one.market, same) if one.known_rules else same)
    return closest(results)


def list_open(pages: Sequence[dict[str, Any]], ticker: str) -> list[OpenQuestion]:
    """Each day and level once, in order."""
    found: dict[tuple[date, Decimal], OpenQuestion] = {}
    for raw in pages:
        for one in _read(raw, ticker):
            if isinstance(one, Found) or not one.known_rules:
                continue
            market = one.market
            if market.closed or not market.active or not market.trading:
                continue
            question = OpenQuestion(
                one.day, one.level, market.question, bool(market.volume or market.last_trade)
            )
            key = (one.day, one.level)
            if key not in found or question.traded:
                found[key] = question
    return [found[key] for key in sorted(found)]


def _read(raw: dict[str, Any], ticker: str) -> Iterator[_Asks | Found]:
    """What the markets of a page ask, if it is about closes of this share above a level."""
    title, form = None, None
    for form in FORMS:
        if title := form.title.fullmatch(str(raw.get("title"))):
            break
    if form is None or title is None or title["share"] != ticker:
        return
    page = read_page(raw)
    if page is None:
        yield Found(MarketStatus.FAILED)
        return
    if page.expected_at is None:
        return
    expected = page.expected_at.astimezone(NEW_YORK.zone).date()
    day = _day_meant(form, title, expected)
    if day is None or abs(day - expected) > NEAR:
        return
    for market in page.markets:
        question = form.question.fullmatch(market.question)
        if question is None:
            continue
        rules = form.rules.match(market.description)
        yield _Asks(
            page,
            market,
            Decimal(question["level"].replace(",", "")),
            day,
            known_rules=rules is not None
            and len(RULE_LIKE.findall(market.description)) == 2
            and _agree(title, question, rules)
            and rules.groupdict().get("year", str(day.year)) == str(day.year),
        )


def _agree(*matches: re.Match[str]) -> bool:
    """Whether title, question and rules name the same share, month and day."""
    said: dict[str, str] = {}
    return all(
        said.setdefault(name, value) == value
        for match in matches
        for name, value in match.groupdict().items()
    )


def _day_meant(form: Form, title: re.Match[str], expected: date) -> date | None:
    """By our own calendar. Titles leave out the year, so the nearest one counts."""
    month = MONTHS.index(title["month"]) + 1
    named = 1 if form is END_OF_MONTH else int(title["day"])
    try:
        start = min(
            (date(expected.year + n, month, named) for n in (-1, 0, 1)),
            key=lambda start: abs(start - expected),
        )
        if form is END_OF_MONTH:
            next_month = (start + timedelta(days=32)).replace(day=1)
            return NEW_YORK.sessions(start, next_month - timedelta(days=1))[-1]
        if form is END_OF_WEEK:
            monday = start - timedelta(days=start.weekday())
            return NEW_YORK.sessions(monday, monday + timedelta(days=6))[-1]
        return start if NEW_YORK.trades_on(start) else None
    except (OutsideCalendar, ValueError):  # Such as 30 February.
        return None
