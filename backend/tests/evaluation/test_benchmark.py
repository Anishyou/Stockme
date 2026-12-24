from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from random import Random

import pytest
from samples import event

from stockme.evaluation import Prior, ReportedEvent, base_rate

NOON = datetime(2027, 2, 1, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)


def test_base_rate_uses_only_earlier_events_of_the_same_country() -> None:
    events = [
        event(1, True, at=NOON),
        event(2, True, at=NOON + HOUR),
        # The same moment as event 2, written in another time zone.
        event(3, False, at=(NOON + HOUR).astimezone(timezone(timedelta(hours=-5)))),
        event(4, True, at=NOON + 2 * HOUR),
        event(5, False, "DE", at=NOON + 2 * HOUR),
    ]
    forecasts = {f.event.id: f.probability for f in base_rate(events)}
    # The prior counts as 5 yes in 10 events.
    # Event 1: 5/10. Events 2 and 3 know only event 1: 6/11 each.
    # Event 4 knows two yes and one no: 7/13. Event 5 is the first in Germany: 5/10.
    assert forecasts == {
        1: 0.5,
        2: pytest.approx(6 / 11),
        3: pytest.approx(6 / 11),
        4: pytest.approx(7 / 13),
        5: 0.5,
    }


def test_prior_can_be_stated() -> None:
    events = [event(1, False, at=NOON), event(2, at=NOON + HOUR)]
    # 0.75 worth 4 events is 3 yes in 4. After one no: 3 in 5.
    first, second = base_rate(events, Prior(share=0.75, events=4))
    assert (first.probability, second.probability) == (0.75, pytest.approx(0.6))


def test_input_order_does_not_matter() -> None:
    rng = Random(2)  # noqa: S311
    events = [
        event(i, rng.random() < 0.6, rng.choice(["US", "DE"]), NOON + rng.randrange(30) * HOUR)
        for i in range(200)
    ]
    expected = base_rate(events)
    for _ in range(20):
        rng.shuffle(events)
        assert base_rate(events) == expected


def test_later_results_do_not_change_earlier_forecasts() -> None:
    past = [event(i, i % 3 > 0, at=NOON + i * HOUR) for i in range(50)]
    future = [event(100 + i, False, at=NOON + (50 + i) * HOUR) for i in range(50)]
    assert base_rate(past + future)[:50] == base_rate(past)


def test_bad_input_is_refused() -> None:
    with pytest.raises(ValueError, match="at least one event"):
        base_rate([])
    with pytest.raises(ValueError, match="Event 3 is listed more than once"):
        base_rate([event(3), event(4), event(3)])


@pytest.mark.parametrize(
    ("share", "events"),
    [(0, 10), (1, 10), (float("nan"), 10), (0.5, 0), (0.5, float("nan")), (0.5, float("inf"))],
)
def test_prior_that_allows_certainty_is_refused(share: float, events: float) -> None:
    with pytest.raises(ValueError, match="prior"):
        Prior(share=share, events=events)


def test_overlapping_questions_know_only_what_had_ended_when_they_were_asked() -> None:
    """Three questions of ten days each, the second asked while the first still ran."""
    day = timedelta(days=1)
    first, second, third = (
        ReportedEvent(n, "US", NOON + (start + 10) * day, True, NOON + start * day, "2027-02")
        for n, start in ((1, 0), (2, 5), (3, 10))
    )
    forecasts = {f.event.id: f.probability for f in base_rate([third, first, second])}
    # The first one ends at the moment when the third is asked, so it is not known yet.
    assert forecasts == {1: 0.5, 2: 0.5, 3: 0.5}
    later = replace(third, asked_at=NOON + 10 * day + HOUR)
    assert base_rate([later, first, second])[-1].probability == pytest.approx(6 / 11)
