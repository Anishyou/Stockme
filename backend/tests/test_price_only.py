"""The forecaster to beat: what the price alone said when a forecast locked."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import islice
from math import exp, log, sqrt
from random import Random
from statistics import NormalDist

import pytest

from stockme.evaluation import Forecast, ReportedEvent, Verdict, compare
from stockme.lab.topics import period_of
from stockme.models import Horizon, PriceQuestion
from stockme.questions.price_only import NoChance, PriceHistory
from tests.price_helpers import NEW_YORK, Price, every_day_one_percent

ASKED = date(2027, 6, 1)  # A Tuesday after its close. The question is about the next Tuesday.
EVENING = NEW_YORK.closing(ASKED) + timedelta(hours=2)
QUESTION = PriceQuestion(
    id=1,
    company_id=1,
    day=date(2027, 6, 8),
    level=Decimal("100.0000"),
    last_close=Decimal("100.0000"),
    last_close_day=ASKED,
    currency="USD",
)
STEADY = {
    day: Price(day, Decimal(close), Decimal(close))
    for day, close in every_day_one_percent(ASKED, 100).items()
}
A_DAY = log(1.01)  # How much the share moves.
PHI = NormalDist().cdf


def about(level: str) -> PriceQuestion:
    return PriceQuestion(
        day=QUESTION.day, level=Decimal(level), last_close_day=ASKED, currency="USD"
    )


def chance(closes: dict[date, Price], at: datetime, question: PriceQuestion = QUESTION) -> object:
    return PriceHistory(NEW_YORK, closes).chance(question, at)


def later(
    close: str, day: date = date(2027, 6, 2), adjusted: str | None = None
) -> dict[date, Price]:
    return {**STEADY, day: Price(day, Decimal(close), Decimal(adjusted or close))}


def test_from_the_last_close_it_is_as_likely_as_not() -> None:
    assert chance(STEADY, EVENING) == 0.5


def test_a_level_further_away_is_less_likely() -> None:
    """Five sessions are left, and the share moves by one percent a day."""
    assert chance(STEADY, EVENING, about("102")) == pytest.approx(
        PHI(-log(1.02) / (A_DAY * sqrt(5))), abs=1e-5
    )
    assert chance(STEADY, EVENING, about("98")) == pytest.approx(
        PHI(-log(0.98) / (A_DAY * sqrt(5))), abs=1e-5
    )


def test_a_later_lock_knows_a_later_close_and_has_fewer_days_left() -> None:
    known = later("101")
    next_evening = EVENING + timedelta(days=1)
    assert chance(known, next_evening) == pytest.approx(PHI(1 / sqrt(4)), abs=1e-5)
    # Early on the next morning, the last close is still the same.
    assert chance(known, next_evening + timedelta(hours=14)) == chance(known, next_evening)


def test_nothing_after_the_lock_goes_into_it() -> None:
    end = later("500")
    assert chance(end, EVENING) == 0.5
    before_opening = NEW_YORK.opening(date(2027, 6, 2)) - timedelta(seconds=1)
    assert chance(end, before_opening) == 0.5


def test_while_the_exchange_is_open_nobody_can_say_what_a_forecast_knew() -> None:
    opening = NEW_YORK.opening(date(2027, 6, 2))
    known = later("101")
    assert chance(known, opening) is NoChance.DURING_TRADING
    closing = NEW_YORK.closing(date(2027, 6, 2))
    assert chance(known, closing - timedelta(seconds=1)) is NoChance.DURING_TRADING
    assert chance(known, closing) == pytest.approx(PHI(1 / sqrt(4)), abs=1e-5)


def test_without_enough_closes_there_is_none() -> None:
    days = sorted(STEADY)
    assert chance({day: STEADY[day] for day in days[-41:]}, EVENING) == 0.5
    assert chance({day: STEADY[day] for day in days[-40:]}, EVENING) is NoChance.CLOSES_MISSING
    # The last close before the lock is not known yet. An older one would make a lock look good.
    assert chance(STEADY, EVENING + timedelta(days=1)) is NoChance.CLOSES_MISSING
    without_the_first = {day: price for day, price in later("101").items() if day != ASKED}
    assert chance(without_the_first, EVENING + timedelta(days=1)) is NoChance.CLOSES_MISSING
    # A share that never moves.
    flat = {day: Price(day, Decimal(100), Decimal(100)) for day in STEADY}
    assert chance(flat, EVENING) is NoChance.CLOSES_MISSING
    assert chance({}, EVENING) is NoChance.CLOSES_MISSING
    other = {**STEADY, ASKED: Price(ASKED, Decimal(100), Decimal(100), currency="EUR")}
    assert chance(other, EVENING) is NoChance.CLOSES_MISSING


def test_one_missing_day_is_no_jump_over_two() -> None:
    gap = sorted(STEADY)[-10]
    assert chance({d: p for d, p in STEADY.items() if d != gap}, EVENING, about("102")) == (
        pytest.approx(chance(STEADY, EVENING, about("102")), abs=1e-5)
    )


def test_splits_count_in_the_shares_of_the_level() -> None:
    """Two for one on the day after the question, and one for five in the weeks before it."""
    halved = {
        day: Price(day, price.close, price.adjusted_close / 2) for day, price in STEADY.items()
    }
    day = date(2027, 6, 2)
    halved[day] = Price(day, Decimal("50.5"), Decimal("50.5"))
    at = EVENING + timedelta(days=1)
    assert chance(halved, at) == pytest.approx(chance(later("101"), at), abs=1e-5)

    middle = sorted(STEADY)[-30]
    joined = {
        day: Price(day, price.close / 5, price.close) if day < middle else price
        for day, price in STEADY.items()
    }
    assert chance(joined, EVENING, about("102")) == pytest.approx(
        chance(STEADY, EVENING, about("102")), abs=1e-5
    )
    # Neither a split nor a dividend: nobody knows how the two days compare.
    odd = later("101", adjusted="75")
    assert chance(odd, at) is NoChance.CLOSES_MISSING


def with_old_adjusted_closes(renewed_from: date) -> dict[date, Price]:
    """Two for one after all these days. The source has only renewed the later ones."""
    return {
        day: price if day < renewed_from else Price(day, price.close, price.adjusted_close / 2)
        for day, price in STEADY.items()
    }


def test_a_later_split_does_not_move_the_price_of_an_old_day() -> None:
    old = with_old_adjusted_closes(sorted(STEADY)[-30])
    for level in ("98", "102"):  # Only one of sixty daily changes is unknown now.
        assert chance(old, EVENING, about(level)) == pytest.approx(
            chance(STEADY, EVENING, about(level)), abs=1e-5
        )


def test_a_dividend_later_than_an_old_day_does_not_hide_its_price() -> None:
    """The renewed days have lost 5% of dividends from their adjusted closes, the old ones not."""
    question_day, day = sorted(STEADY)[-1], date(2027, 6, 2)
    paid = {
        day: Price(day, Decimal("101"), Decimal("95.95")),
        question_day: STEADY[question_day],
    }
    at = EVENING + timedelta(days=1)
    assert chance({**STEADY, **paid}, at) == pytest.approx(chance(later("101"), at), abs=1e-5)


def test_a_split_that_is_not_worked_in_yet_is_no_daily_move() -> None:
    middle = sorted(STEADY)[-30]
    raw = {
        day: Price(day, price.close * 2, price.close * 2) if day < middle else price
        for day, price in STEADY.items()
    }
    assert chance(raw, EVENING, about("102")) == pytest.approx(
        chance(STEADY, EVENING, about("102")), abs=1e-5
    )


def test_between_question_and_lock_every_split_has_to_fit_the_price() -> None:
    next_evening = EVENING + timedelta(days=1)
    day = date(2027, 6, 2)
    *early, fifth = islice(NEW_YORK.sessions_after(day), 5)

    def and_then(closes: dict[date, Price], days: list[date]) -> dict[date, Price]:
        return {**closes, **{day: Price(day, Decimal(51), Decimal(51)) for day in days}}

    # It stood still, and only the later day was renewed after another split. That stays so.
    unmoved = later("101", adjusted="50.5")
    assert chance(unmoved, next_evening) is NoChance.CLOSES_MISSING
    assert chance(and_then(unmoved, [*early, fifth]), next_evening) is NoChance.CLOSES_MISSING
    # It halved, and nothing is known after it.
    halved = later("50.5")
    assert chance(halved, next_evening) is NoChance.CLOSES_MISSING
    assert chance(and_then(halved, early), next_evening) is NoChance.CLOSES_MISSING
    # After five sessions, the source would have worked a split in. So the fall was real.
    said = chance(and_then(halved, [*early, fifth]), next_evening)
    assert isinstance(said, float)
    assert said < 0.01


def test_days_before_the_calendar_are_left_out() -> None:
    first = NEW_YORK.sessions(date(2026, 1, 2), date(2026, 3, 31))
    closes = {
        day: Price(day, Decimal(100 + n % 2), Decimal(100 + n % 2)) for n, day in enumerate(first)
    }
    old = date(2025, 12, 31)
    closes[old] = Price(old, Decimal(1), Decimal(1))
    question = PriceQuestion(
        day=date(2026, 4, 8), level=Decimal(100), last_close_day=first[-1], currency="USD"
    )
    said = chance(closes, NEW_YORK.closing(first[-1]), question)
    assert isinstance(said, float)
    early = NEW_YORK.closing(first[5])
    question.last_close_day = first[5]
    assert chance(closes, early, question) is NoChance.CLOSES_MISSING


@pytest.mark.parametrize("ended", [0, 2])
def test_who_only_knows_the_price_does_not_look_skilled(ended: int) -> None:
    """The forecasts are as good as the last close before the lock allows, early and late. The
    whole simulation, with other horizons, is in docs/specs/022-price-questions.md."""
    verdicts = [_verdict_of_a_year(Random(f"{ended}{n}"), ended) for n in range(12)]  # noqa: S311
    assert sum(verdict is not Verdict.NO_CLEAR_DIFFERENCE for verdict in verdicts) <= 2


def _verdict_of_a_year(random: Random, ended: int) -> Verdict:
    days = NEW_YORK.sessions(date(2026, 1, 2), date(2027, 6, 30))
    market = [random.gauss(0, 0.012) for _ in days]
    against, mine = [], []
    for share in range(10):
        price, closes = 100.0, {}
        for day, move in zip(days, market, strict=True):
            price *= exp(move + random.gauss(0, 0.016))
            closes[day] = Price(day, Decimal(f"{price:.2f}"), Decimal(f"{price:.2f}"))
        history = PriceHistory(NEW_YORK, closes)
        for asked in range(70, len(days) - 5, 5):
            level, end = closes[days[asked]].close, days[asked + 5]
            question = PriceQuestion(
                day=end, level=level, last_close_day=days[asked], currency="USD"
            )
            locked_day = days[asked + ended]
            at = NEW_YORK.closing(end)
            event = ReportedEvent(
                1000 * share + asked,
                "US",
                at,
                closes[end].close > level,
                period_of(Horizon.WEEK, at),
            )
            baseline = history.chance(question, NEW_YORK.closing(locked_day) + timedelta(hours=1))
            assert isinstance(baseline, float)
            against.append(Forecast(event, baseline))
            # Somebody who knows how the share really moves, and nothing else.
            known = log(closes[locked_day].close / level) / (0.02 * sqrt(5 - ended))
            mine.append(Forecast(event, PHI(known)))
    return compare(mine, against).verdict
