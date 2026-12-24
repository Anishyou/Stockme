"""Small pieces of the replies."""

from collections.abc import Iterable, Sequence
from datetime import date
from decimal import ROUND_HALF_UP, ROUND_UP, Decimal

LONGEST_QUOTE = 60
MOST_NAMED = 5  # So many companies or odd words fit into a reply that is still read.
CENT = Decimal("0.01")


def count(number: int, what: str) -> str:
    return f"{many(number)} {what}" + ("" if number == 1 else "s")


def many(number: int) -> str:
    """Nobody needs to read all digits of a number that is far too large."""
    return f"{number:,}" if number < 1_000_000 else "a million or more"


def listed(parts: Iterable[str], word: str = "and") -> str:
    *first, last = parts
    return f"{', '.join(first)} {word} {last}" if first else last


def quote(text: str) -> str:
    """Words of the user, or of whoever wrote what they pasted. So: short, and printable."""
    text = "".join(letter for letter in text if letter.isprintable())
    return f'"{text if len(text) <= LONGEST_QUOTE else text[:LONGEST_QUOTE] + "..."}"'


def some(parts: Sequence[str], word: str = "and") -> str:
    if len(parts) > MOST_NAMED:
        parts = [*parts[:MOST_NAMED], f"{len(parts) - MOST_NAMED:,} more"]
    return listed(parts, word)


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def written_day(day: date) -> str:
    """'23 Jan 2027', as everywhere in the interface."""
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def dollars(amount: Decimal, *, at_most: bool = False) -> str:
    if 0 < amount < CENT:
        return "less than $0.01"
    return f"${amount.quantize(CENT, ROUND_UP if at_most else ROUND_HALF_UP):,}"


def apart(one: Decimal, other: Decimal) -> tuple[str, str]:
    """Two amounts that are not the same, with as many digits as it takes to see that."""
    digits = 2
    while digits < 8 and round(other, digits) in (0, round(one, digits)):
        digits += 2
    return _exactly(one, digits), _exactly(other, digits)


def exact(amount: Decimal) -> str:
    """Such as $2.00, and up to four digits if they say something, as in $0.0125."""
    return _exactly(amount, 4)


def _exactly(amount: Decimal, digits: int) -> str:
    whole, _, rest = f"{round(amount, digits):,.{digits}f}".partition(".")
    return f"${whole}.{rest.rstrip('0').ljust(2, '0')}"


def about(amount: Decimal) -> str:
    said = dollars(amount)
    return said if said.startswith("less") else f"about {said}"
