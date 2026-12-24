"""Which model is best, judged only on events that every listed model forecast.

The leader is picked because its score is low, and part of that is luck. Among
many equally good models the luckiest and the unluckiest easily look different.
So the intervals here are wider than in a plain comparison: with a Bonferroni
correction for every possible pair of models, all of them together hold the truth
in about 95% of cases. The more models are listed, the harder it is to be behind.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from math import comb, fsum

from stockme.evaluation.comparison import (
    DEFAULT_SEED,
    Verdict,
    cluster_name,
    compare_on,
    too_little_data,
)
from stockme.evaluation.events import Forecast, index_by_event, shared_events
from stockme.evaluation.intervals import CONFIDENCE, Interval
from stockme.evaluation.scores import forecast_score


class Standing(StrEnum):
    LEADER = "leader"
    TIED_WITH_LEADER = "tied_with_leader"
    BEHIND_LEADER = "behind_leader"
    # Neither tied nor behind: nothing can be said yet.
    NOT_ENOUGH_DATA = "not_enough_data"


# The leader has the lowest mean, so no other model can come out as better.
STANDINGS = {
    Verdict.SECOND_BETTER: Standing.BEHIND_LEADER,
    Verdict.NO_CLEAR_DIFFERENCE: Standing.TIED_WITH_LEADER,
    Verdict.NOT_ENOUGH_DATA: Standing.NOT_ENOUGH_DATA,
}


@dataclass(frozen=True, slots=True)
class LeaderboardEntry:
    """`mean_brier` covers the shared events only, `forecasts` counts all of the model's own.

    `behind_leader_by` and `interval` are empty for the leader and without a ranking. The
    interval is wider than 95% on its own: 95% is the share for the whole leaderboard.
    """

    model: str
    rank: int | None
    standing: Standing
    mean_brier: float | None
    forecasts: int
    behind_leader_by: float | None
    interval: Interval | None


@dataclass(frozen=True, slots=True)
class Leaderboard:
    """Best model first. Without a ranking, by name, and `not_ranked_because` says why."""

    shared_events: int
    clusters: int
    not_ranked_because: str | None
    entries: tuple[LeaderboardEntry, ...]


def leaderboard(
    forecasts_by_model: Mapping[str, Iterable[Forecast]], *, seed: int = DEFAULT_SEED
) -> Leaderboard:
    if not forecasts_by_model:
        raise ValueError("The leaderboard needs at least one model")
    models = {
        name: index_by_event(forecasts_by_model[name], f"Model {name}")
        for name in sorted(forecasts_by_model)
    }
    events = shared_events(models.values())
    clusters = len({event.cluster for event in events})
    means = {
        name: fsum(forecast_score(own[e.id]) for e in events) / len(events)
        for name, own in models.items()
        if events
    }
    because = too_little_data(len(events), clusters, cluster_name(events))
    order = list(models) if because else sorted(models, key=lambda name: (means[name], name))

    # Every pair counts, not only those with the leader: any model could have led.
    pairs = max(comb(len(models), 2), 1)
    confidence = 1 - (1 - CONFIDENCE) / pairs

    entries = []
    for name in order:
        rank, standing, comparison = None, Standing.NOT_ENOUGH_DATA, None
        if because is None:
            # Equal scores share a rank, so that the name does not decide it.
            rank = 1 + sum(mean < means[name] for mean in means.values())
            if name == order[0]:
                standing = Standing.LEADER
            else:
                comparison = compare_on(events, models[name], models[order[0]], seed, confidence)
                standing = STANDINGS[comparison.verdict]
        entries.append(
            LeaderboardEntry(
                model=name,
                rank=rank,
                standing=standing,
                mean_brier=means.get(name),
                forecasts=len(models[name]),
                behind_leader_by=comparison.mean_difference if comparison else None,
                interval=comparison.interval if comparison else None,
            )
        )
    return Leaderboard(
        shared_events=len(events),
        clusters=clusters,
        not_ranked_because=because,
        entries=tuple(entries),
    )
