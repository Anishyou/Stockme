from random import Random

import pytest
from samples import always, event, season, seasons

from stockme.evaluation import Forecast, ReportedEvent, Standing, leaderboard


def test_leader_tie_and_loser() -> None:
    # 29 yes and 1 no, in seasons of 10.
    # Always 90%: (29 * 0.01 + 0.81) / 30 = 1.10 / 30. Always 80%: (29 * 0.04 + 0.64) / 30
    # = 1.80 / 30. Always 50%: 0.25.
    # Three models make three pairs, so each interval covers 1 - 0.05 / 3 = 98.33%.
    # Student's t for 2 degrees is then 0.98333 * sqrt(2 / (1 - 0.98333^2)) = 7.6488.
    # 80% against 90%: 0.03 on a yes, -0.17 on the no. The seasons give 0.03, 0.03, 0.01:
    # mean 0.02333, standard error 0.0066667, reach 0.05099, so the interval goes from
    # -0.0277 to 0.0743 and includes zero: tied.
    # 50% against 90%: mean 0.21333, standard error 0.026667 (see test_comparison),
    # reach 0.20397, from 0.0094 to 0.4173: behind.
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
    assert calm.interval.low == pytest.approx(-0.0277, abs=0.003)
    assert calm.interval.high == pytest.approx(0.0743, abs=0.003)
    assert coin.behind_leader_by == pytest.approx(0.64 / 3)
    assert coin.interval is not None
    assert coin.interval.low == pytest.approx(0.0094, abs=0.008)
    assert coin.interval.high == pytest.approx(0.4173, abs=0.008)


def test_equally_good_models_are_rarely_called_behind() -> None:
    # Ten models see the true chance of a yes with the same amount of error. With
    # plain 95% intervals about half of these boards called some model behind.
    rng = Random(8)  # noqa: S311
    boards_with_a_loser = 0
    for _ in range(200):
        chances = [rng.uniform(0.3, 0.8) for _ in range(60)]
        events = [
            ReportedEvent(e.id, e.country, e.reported_at, rng.random() < chance)
            for chance, e in zip(chances, seasons(*[(10, 0)] * 6), strict=True)
        ]
        board = leaderboard(
            {
                f"model {i}": [
                    Forecast(e, chance + rng.uniform(-0.2, 0.2))
                    for chance, e in zip(chances, events, strict=True)
                ]
                for i in range(10)
            }
        )
        boards_with_a_loser += any(e.standing is Standing.BEHIND_LEADER for e in board.entries)
    assert boards_with_a_loser / 200 <= 0.05


def test_the_seed_reaches_the_intervals() -> None:
    events = seasons((10, 0), (5, 5), (8, 2))
    models = {"a": always(0.9, events), "b": always(0.5, events)}
    assert leaderboard(models, seed=1) == leaderboard(models, seed=1)
    assert leaderboard(models, seed=1) != leaderboard(models, seed=2)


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
