from random import Random

import pytest
from samples import always, event, season, seasons

from stockme.evaluation import Forecast, Standing, leaderboard


def test_leader_tie_and_loser() -> None:
    # 29 yes and 1 no, in seasons of 10.
    # Always 90%: (29 * 0.01 + 0.81) / 30 = 1.10 / 30. Always 80%: (29 * 0.04 + 0.64) / 30
    # = 1.80 / 30. Always 50%: 0.25.
    # 80% against 90%: 0.03 on a yes, -0.17 on the no. The seasons give 0.03, 0.03, 0.01:
    # mean 0.02333, standard error 0.0066667, reach 4.3027 * 0.0066667 = 0.02868, so the
    # interval goes from -0.0054 to 0.0520 and includes zero: tied.
    # 50% against 90%: 0.21333 with a reach of 0.11474 (see test_comparison): behind.
    events = seasons((10, 0), (10, 0), (9, 1))
    unshared = always(0.0, season(9, yes=5))
    board = leaderboard(
        {
            "coin": always(0.5, events),
            "bold": always(0.9, events) + unshared,
            "calm": always(0.8, events),
        }
    )
    assert (board.shared_events, board.clusters, board.not_ranked_because) == (30, 3, None)
    assert [(e.model, e.rank, e.standing) for e in board.entries] == [
        ("bold", 1, Standing.LEADER),
        ("calm", 2, Standing.TIED_WITH_LEADER),
        ("coin", 3, Standing.BEHIND_LEADER),
    ]
    bold, calm, coin = board.entries
    assert bold.mean_brier == pytest.approx(1.10 / 30)
    assert (bold.forecasts, bold.behind_leader_by, bold.interval) == (35, None, None)
    assert calm.mean_brier == pytest.approx(0.06)
    assert calm.behind_leader_by == pytest.approx(0.70 / 30)
    assert calm.interval is not None
    assert calm.interval.low == pytest.approx(-0.0054, abs=0.0015)
    assert calm.interval.high == pytest.approx(0.0520, abs=0.0015)
    assert coin.behind_leader_by == pytest.approx(0.64 / 3)
    assert coin.interval is not None and coin.interval.low > 0


@pytest.mark.parametrize(
    ("yes_and_no", "because"),
    [([(10, 0), (10, 0), (8, 1)], "At least 30"), ([(40, 0), (40, 5)], "At least 3 are")],
)
def test_no_ranking_with_too_little_data(yes_and_no: list[tuple[int, int]], because: str) -> None:
    events = seasons(*yes_and_no)
    board = leaderboard({"b": always(0.9, events), "a": always(0.1, events)})
    assert because in (board.not_ranked_because or "")
    # By name: an order by score would look like a ranking.
    assert [e.model for e in board.entries] == ["a", "b"]
    assert {(e.rank, e.standing) for e in board.entries} == {(None, Standing.NOT_ENOUGH_DATA)}


def test_models_without_shared_events() -> None:
    board = leaderboard(
        {
            "a": always(0.9, season(0, 40)),
            "b": always(0.9, season(1, 40)),
            "c": always(1, season(2, 9)),
        }
    )
    assert board.shared_events == 0
    assert board.not_ranked_because == "There are no shared events yet"
    assert [(e.mean_brier, e.forecasts) for e in board.entries] == [
        (None, 40),
        (None, 40),
        (None, 9),
    ]


def test_equal_models_share_the_first_place() -> None:
    events = seasons((10, 0), (5, 5), (8, 2))
    board = leaderboard(
        {"b": always(0.7, events), "a": always(0.7, events), "z": always(0, events)}
    )
    assert [(e.model, e.rank) for e in board.entries] == [("a", 1), ("b", 1), ("z", 3)]
    assert board.entries[1].standing is Standing.TIED_WITH_LEADER


def test_unmeasurable_difference_is_neither_tied_nor_behind() -> None:
    events = seasons((10, 0), (10, 0), (10, 0))
    board = leaderboard({"a": always(0.9, events), "b": always(0.5, events)})
    assert board.entries[1].standing is Standing.NOT_ENOUGH_DATA
    assert board.entries[1].behind_leader_by == pytest.approx(0.24)


def test_input_order_does_not_matter() -> None:
    rng = Random(5)  # noqa: S311
    events = [e for i in range(5) for e in season(i, rng.randrange(5, 20), rng.randrange(1, 9))]
    models = {name: [Forecast(e, rng.random()) for e in events] for name in "abcd"}
    expected = leaderboard(models)
    for _ in range(5):
        names = list(models)
        rng.shuffle(names)
        for forecasts in models.values():
            rng.shuffle(forecasts)
        assert leaderboard({name: models[name] for name in names}) == expected


def test_bad_input_is_refused() -> None:
    with pytest.raises(ValueError, match="at least one model"):
        leaderboard({})
    with pytest.raises(ValueError, match="Model b has no forecasts"):
        leaderboard({"a": always(0.5, [event(1)]), "b": []})
    with pytest.raises(ValueError, match="Event 1 has a different result"):
        leaderboard({"a": always(0.5, [event(1)]), "b": always(0.5, [event(1, False)])})
