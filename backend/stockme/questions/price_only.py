"""What the share price alone said about a question when a forecast locked.

This is the forecaster to beat: it reads no news and has no opinion, but it knows what everybody
could know. Without it, a forecast that locks later looks like a better one. Agents never see
any of it. The reasons and the simulation are in docs/specs/022-price-questions.md.
"""

from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from itertools import islice, pairwise
from math import fsum, log, sqrt
from statistics import NormalDist

from stockme.models import PriceQuestion
from stockme.questions.calendar import ONE_DAY, Exchange, OutsideCalendar
from stockme.questions.closes import ClosingPrice, jumped, shares_along, shares_since

# The daily changes that say how much a share moves, and how many of them may not be missing.
SESSIONS = 60
ENOUGH = 40
STANDARD_NORMAL = NormalDist()


class NoChance(StrEnum):
    # The forecast may have seen the price of that moment, and only closes are stored.
    DURING_TRADING = "during_trading"
    CLOSES_MISSING = "closes_missing"  # Or there was a split that nobody can work out.


class PriceHistory:
    """All stored closes of one share."""

    def __init__(self, exchange: Exchange, closes: Mapping[date, ClosingPrice]) -> None:
        self._exchange = exchange
        self._closes = closes
        self._changes = dict(self._daily_changes())

    def _daily_changes(self) -> list[tuple[date, float]]:
        """By the later day, as logarithms and in the same shares. Not across a missing day, and
        not where the price does not fit the splits. That also leaves out the rare day on which a
        share really moved by a third."""
        changes = []
        for before, after in pairwise(self._closes[day] for day in sorted(self._closes)):
            try:
                neighbours = len(self._exchange.sessions(before.day, after.day)) == 2
            except OutsideCalendar:
                continue
            shares = shares_since(before, after) if neighbours else None
            if shares is not None and not jumped(before, after, shares):
                changes.append((after.day, log(after.close * shares / before.close)))
        return changes

    def _shares(self, first: date, last: date) -> Decimal | None:
        days = sorted(day for day in self._closes if first <= day <= last)
        return shares_along(self._exchange, [self._closes[day] for day in days], max(self._closes))

    def chance(self, question: PriceQuestion, locked_at: datetime) -> float | NoChance:
        """Of a yes, for a share that wanders without a direction from its last close on, as
        much a day as in the sessions before. Nothing after the lock goes into it."""
        exchange = self._exchange
        if exchange.is_open(locked_at):
            return NoChance.DURING_TRADING
        try:
            ended = list(islice(exchange.ended_sessions(locked_at), SESSIONS))
        except OutsideCalendar:
            return NoChance.CLOSES_MISSING
        asked, last = self._closes.get(question.last_close_day), self._closes.get(ended[0])
        shares = self._shares(asked.day, last.day) if asked and last else None
        changes = [self._changes[day] for day in ended if day in self._changes]
        spread = sqrt(fsum(change**2 for change in changes) / len(changes)) if changes else 0.0
        if last is None or shares is None or len(changes) < ENOUGH or not spread:
            return NoChance.CLOSES_MISSING
        if last.currency != question.currency:
            return NoChance.CLOSES_MISSING
        left = len(exchange.sessions(last.day + ONE_DAY, question.day))
        above = log(last.close * shares / question.level)
        return STANDARD_NORMAL.cdf(above / (spread * sqrt(left)))
