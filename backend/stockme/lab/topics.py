"""What the Lab scores together: one question, and for closes also one horizon and one kind of
level. The reasons for every number are in docs/specs/022-price-questions.md."""

from dataclasses import dataclass
from datetime import datetime

from stockme.evaluation import DEFAULT_PRIOR, Prior
from stockme.models import Horizon, LevelKind, Question, SubjectKind

# How often a large share stands above its last close after such a time, without dividends.
# Rough numbers from memory. Worth many questions, because those of one month move together.
GOES_UP = {
    Horizon.WEEK: Prior(share=0.52, events=100),
    Horizon.MONTH: Prior(share=0.54, events=100),
    Horizon.QUARTER: Prior(share=0.57, events=100),
}


@dataclass(frozen=True, slots=True)
class Topic:
    question: Question
    horizon: Horizon | None = None  # These two only for closes_above.
    level: LevelKind | None = None

    @property
    def kind(self) -> SubjectKind:
        if self.question is Question.CLOSES_ABOVE:
            return SubjectKind.PRICE
        return SubjectKind.EARNINGS

    @property
    def prior(self) -> Prior | None:
        """Where the base rate starts, or None if there is no sensible one."""
        if self.horizon is None:
            return DEFAULT_PRIOR
        # How often a chosen level is passed depends on how far away it was chosen.
        return GOES_UP[self.horizon] if self.level is LevelKind.LAST_CLOSE else None


def period_of(horizon: Horizon, closes_at: datetime) -> str:
    """Questions whose days fall into one period count as moving together, in both countries.
    Each period is several times as long as the time that its questions look ahead."""
    year, month = closes_at.year, closes_at.month
    if horizon is Horizon.WEEK:
        return f"{year}-{month:02}"
    if horizon is Horizon.MONTH:
        return f"{year}-Q{(month + 2) // 3}"
    return str(year)
