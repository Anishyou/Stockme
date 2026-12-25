"""The one turn for news after a result, and that whoever looks back by itself waits for it."""

from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest

from stockme.models import Company, EarningsEvent, Question
from stockme.sources import EodhdNews
from stockme.sources.after_result import news_after_report
from tests.eodhd import Enter, World, article, enter  # noqa: F401
from tests.helpers import ScriptedFake
from tests.look_back_helpers import answering, explained, is_look_back, look_around, scored, switch
from tests.price_helpers import move_lock

NO = 0.3


@pytest.fixture(autouse=True)
def says(fake: ScriptedFake) -> None:
    fake.answer = answering(NO, explained())


async def had_a_turn(world: World, *tickers: str) -> None:
    """The first one the longest time ago, and the last one yesterday."""
    for ago, ticker in enumerate(reversed(tickers), start=1):
        await world.change(
            "INSERT INTO counted_requests (provider, purpose, symbol, company_id, day, calls, "
            "state, asked_at) SELECT 'eodhd', 'news', ticker, id, "
            f"(now() AT TIME ZONE 'UTC')::date - {ago}, 5, 'answered', now() - interval '{ago} "
            f"days' FROM companies WHERE ticker = '{ticker}'"
        )


async def reported(world: World, *, ticker: str = "EXA", days_ago: float) -> None:
    run = await scored(world.client, world.app, ticker=ticker, days_ago=days_ago)
    # Long before the report, also after some days of the tests have passed.
    await move_lock(world.app, run["id"], datetime.now(UTC) - timedelta(days=20))


async def a_day_passes(world: World) -> None:
    await world.next_day()
    await world.change("UPDATE earnings_events SET report_at = report_at - interval '1 day'")


async def asked(world: World) -> list[str]:
    """Who had a turn today."""
    before = len(world.eodhd.asked("/api/news"))
    for _ in range(3):  # Every hour nothing more happens.
        await world.catch_up()
    return [symbol.split(".")[0] for symbol in world.eodhd.asked("/api/news")[before:]]


async def test_one_turn_once_the_day_after_is_over(
    enter: Enter,  # noqa: F811
) -> None:
    async with enter(EodhdNews, eodhd_news_calls=10) as world:  # One company each day.
        await switch(world.client)
        await reported(world, ticker="REP", days_ago=1)
        await world.add("AHEAD", report_in=30)
        await world.add("SOON", report_in=30)
        await had_a_turn(world, "AHEAD", "SOON", "REP")
        assert await asked(world) == ["AHEAD"]  # The day after the result is still on.
        await a_day_passes(world)
        await a_day_passes(world)
        assert await asked(world) == ["REP"]
        # It costs the others one day.
        for ticker in ("SOON", "AHEAD", "SOON", "AHEAD"):
            await a_day_passes(world)
            assert await asked(world) == [ticker]


async def days_since_the_last_turn(world: World, days: int) -> None:
    await world.change(
        f"UPDATE counted_requests SET asked_at = asked_at - interval '{days} days', "
        f"day = day - {days}"
    )


@pytest.mark.parametrize("chosen", [None, "openrouter:vendor/paid"])
async def test_no_turn_that_nobody_can_use(
    enter: Enter,  # noqa: F811
    chosen: str | None,
) -> None:
    """The switch is off, or on with a model that does not look at made-up forecasts."""
    async with enter(EodhdNews, eodhd_news_calls=10) as world:
        if chosen:
            await world.change(
                "INSERT INTO look_back_switches (is_on, model, at_most_usd) VALUES "
                f"(true, '{chosen}', 1)"
            )
        await reported(world, ticker="REP", days_ago=3)
        await world.add("AHEAD", report_in=30)
        await had_a_turn(world, "AHEAD", "REP")
        await days_since_the_last_turn(world, 4)
        assert await asked(world) == ["AHEAD"]


async def test_results_that_keep_coming_take_no_turn_from_who_waited_longest(
    enter: Enter,  # noqa: F811
) -> None:
    async with enter(EodhdNews) as world:  # Two companies each day.
        await switch(world.client)
        for number, age in enumerate((3, 3, 2, 2)):
            await reported(world, ticker=f"REP{number}", days_ago=age)
        await world.add("AHEAD", report_in=30)
        await world.add("WAITS", report_in=30)
        await had_a_turn(world, "WAITS")
        await days_since_the_last_turn(world, 9)
        await had_a_turn(world, "AHEAD", "REP0", "REP1", "REP2", "REP3")
        await days_since_the_last_turn(world, 4)
        assert await asked(world) == ["WAITS", "REP0"]
        # One of them a day, although four are due by now.
        await a_day_passes(world)
        assert await asked(world) == ["REP1", "AHEAD"]


async def test_one_that_fails_does_not_stay_in_front(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdNews, eodhd_news_calls=10) as world:
        await switch(world.client)
        await reported(world, ticker="REP", days_ago=3)
        await world.add("AHEAD", report_in=30)
        await had_a_turn(world, "AHEAD", "REP")
        await days_since_the_last_turn(world, 4)
        world.eodhd.status = {"": 404}
        assert await asked(world) == ["REP"]
        assert await world.rows(
            "SELECT state FROM counted_requests WHERE asked_at > now() - interval '1 hour'"
        ) == [("refused",)]
        world.eodhd.status = {}
        await a_day_passes(world)
        assert await asked(world) == ["AHEAD"]


async def test_a_fault_in_looking_back_does_not_stop_the_news(enter: Enter) -> None:  # noqa: F811
    async def broken() -> Mapping[int, date]:
        raise RuntimeError("an odd forecast")

    async with enter(EodhdNews) as world:
        await world.add("AHEAD", report_in=30)
        source = world.app.state.collector.sources[0]
        assert isinstance(source, EodhdNews)
        source.awaited = broken
        assert await asked(world) == ["AHEAD"]
        assert (await world.client.get("/api/sources")).status_code == 200


async def test_the_page_names_who_waits_in_the_same_order(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdNews, eodhd_news_calls=10) as world:
        await switch(world.client)
        await reported(world, ticker="REP", days_ago=3)
        await world.add("AHEAD", report_in=30)
        await had_a_turn(world, "AHEAD", "REP")
        await days_since_the_last_turn(world, 4)
        waiting = (await world.sources())["eodhd-news"]["allowance"]["waiting"]
        assert waiting == ["AHEAD AG"]


@pytest.mark.parametrize(
    ("country", "report_at"),
    [("US", "2027-03-25T21:30:00+00:00"), ("DE", "2027-12-23T18:00:00+00:00")],
)
def test_there_are_six_whole_days_for_it_also_after_a_long_weekend(
    country: str, report_at: str
) -> None:
    """The last evening before Easter or Christmas."""
    event = EarningsEvent(report_at=datetime.fromisoformat(report_at))
    news = news_after_report(event, Company(id=1, country=country), Question.BEATS_INDEX)
    first_moment = datetime.combine(news.first_day, time(), UTC)
    assert news.end <= first_moment < news.end + timedelta(days=1)
    assert news.last_call == news.end + timedelta(days=6)


async def test_looking_back_by_itself_waits_for_that_turn(
    enter: Enter,  # noqa: F811
    fake: ScriptedFake,
) -> None:
    async with enter(EodhdNews, collect_daily=True) as world:
        await switch(world.client)
        await reported(world, days_ago=4)
        await world.change(  # The last collection was before the news were complete.
            "INSERT INTO collected_days (source, company_id, day) SELECT 'eodhd-news', id, "
            "(now() AT TIME ZONE 'UTC')::date - 3 FROM companies"
        )
        assert await look_around(world.app) == []
        assert not any(map(is_look_back, fake.prompts))

        world.eodhd.news = [article(days_ago=3.5, content="A tax refund came in.")]
        await world.catch_up()
        assert len(await look_around(world.app)) == 1
        [prompt] = filter(is_look_back, fake.prompts)
        assert "Published after the lock" in prompt.user
        assert "A tax refund came in." in prompt.user
        # Still one try only, whatever is collected later.
        await world.next_day()
        await world.catch_up()
        assert await look_around(world.app) == []


@pytest.mark.parametrize(
    ("changes", "days_ago"),
    [
        ({"collect_daily": True}, 9),  # Six days after the end of the day after.
        ({"collect_daily": False}, 4),  # Nobody collects, so there is nothing to wait for.
        ({"collect_daily": True, "eodhd_api_key": None}, 4),
    ],
)
async def test_it_does_not_wait_for_ever(
    enter: Enter,  # noqa: F811
    changes: dict[str, Any],
    days_ago: int,
) -> None:
    async with enter(EodhdNews, **changes) as world:
        await switch(world.client)
        await reported(world, days_ago=days_ago)
        assert len(await look_around(world.app)) == 1
