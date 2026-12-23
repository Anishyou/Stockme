"""Turning the judges' answers into one forecast. Pure maths on exact decimals,
so that anybody can repeat it from the published votes."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from statistics import median

LOWEST = Decimal("0.01")
HIGHEST = Decimal("0.99")
SIX_PLACES = Decimal("0.000001")


@dataclass(frozen=True)
class Combined:
    median: Decimal
    geometric_mean: Decimal
    mean: Decimal


def reconcile(yes: Decimal, no: Decimal) -> Decimal:
    """One chance out of two answers. Models lean towards yes, and asking for both cancels that."""
    return min(max((yes + 1 - no) / 2, LOWEST), HIGHEST)


def combine(chances: Sequence[Decimal]) -> Combined:
    """The middle one counts. The other two are kept to see later which does best."""
    count = len(chances)
    # The geometric mean of odds is the mean of their logarithms.
    logs = [(chance / (1 - chance)).ln() for chance in chances]
    odds = (sum(logs, Decimal(0)) / count).exp()
    return Combined(
        median=median(chances).quantize(SIX_PLACES),
        geometric_mean=(odds / (1 + odds)).quantize(SIX_PLACES),
        mean=(sum(chances, Decimal(0)) / count).quantize(SIX_PLACES),
    )
