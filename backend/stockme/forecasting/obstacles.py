"""Why a run cannot start: a fixed word for programs together with a sentence for people."""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class BlockedBy(StrEnum):
    NO_COMPANY = "no_company"
    REPORT_TIME_PASSED = "report_time_passed"
    DEADLINE_PASSED = "deadline_passed"  # Only for questions about the share price.
    REPORTED = "reported"  # The source says so, although the report time is still ahead.
    NO_KEY = "no_key"
    NO_PRICE = "no_price"
    NO_BUDGET = "no_budget"
    BUDGET_TOO_LOW = "budget_too_low"  # Less of it is left than the run may spend.
    OVER_RUN_BUDGET = "over_run_budget"  # The run usually costs more than one run may spend.


@dataclass(frozen=True)
class Shortage:
    """The figures behind BUDGET_TOO_LOW."""

    limit_usd: Decimal
    left_usd: Decimal
    needed_usd: Decimal


@dataclass(frozen=True)
class Obstacle:
    word: BlockedBy
    text: str
    shortage: Shortage | None = None


class CannotStart(Exception):
    """A start that is refused, by hand or by itself. The message is for people; the API sends it
    with the status. The word is there if a program has to tell it from others."""

    def __init__(self, status: int, message: str, word: StrEnum | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.word = word
