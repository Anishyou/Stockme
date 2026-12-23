"""The numbers behind the Lab: pure functions, no database, no model."""

from stockme.evaluation.benchmark import DEFAULT_PRIOR, Prior, base_rate
from stockme.evaluation.comparison import (
    Comparison,
    Verdict,
    compare,
)
from stockme.evaluation.events import Forecast, ReportedEvent
from stockme.evaluation.intervals import Interval
from stockme.evaluation.planning import ResultsEstimate, results_needed
from stockme.evaluation.ranking import (
    Leaderboard,
    LeaderboardEntry,
    Standing,
    leaderboard,
)
from stockme.evaluation.scores import (
    CalibrationGroup,
    VersionScore,
    brier_score,
    calibration,
    version_score,
)

__all__ = [
    "DEFAULT_PRIOR",
    "CalibrationGroup",
    "Comparison",
    "Forecast",
    "Interval",
    "Leaderboard",
    "LeaderboardEntry",
    "Prior",
    "ReportedEvent",
    "ResultsEstimate",
    "Standing",
    "Verdict",
    "VersionScore",
    "base_rate",
    "brier_score",
    "calibration",
    "compare",
    "leaderboard",
    "results_needed",
    "version_score",
]
