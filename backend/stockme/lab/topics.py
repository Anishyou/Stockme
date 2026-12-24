"""What the Lab scores together: one question, and for closes also one horizon and one kind of
level. The reasons for every number are in docs/specs/022-price-questions.md."""

from dataclasses import dataclass
from datetime import datetime

from stockme.models import Horizon, LevelKind, Question, SubjectKind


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


def period_of(horizon: Horizon, closes_at: datetime) -> str:
    """Questions whose days fall into one period count as moving together, in both countries.
    Each period is several times as long as the time that its questions look ahead."""
    year, month = closes_at.year, closes_at.month
    if horizon is Horizon.WEEK:
        return f"{year}-{month:02}"
    if horizon is Horizon.MONTH:
        return f"{year}-Q{(month + 2) // 3}"
    return str(year)
