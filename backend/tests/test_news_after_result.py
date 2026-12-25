"""The one turn for news after a result, and that whoever looks back by itself waits for it."""

from typing import Any

import pytest

from stockme.sources import EodhdNews
from tests.eodhd import Enter, World, article, enter  # noqa: F401
from tests.helpers import ScriptedFake
from tests.look_back_helpers import answering, explained, is_look_back, look_around, scored, switch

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


async def a_day_passes(world: World) -> None:
    await world.next_day()
    await world.change("UPDATE earnings_events SET report_at = report_at - interval '1 day'")


async def asked(world: World) -> list[str]:
    """Who had a turn today."""
    before = len(world.eodhd.asked("/api/news"))
    for _ in range(3):  # Every hour nothing more happens.
        await world.catch_up()
    return [symbol.split(".")[0] for symbol in world.eodhd.asked("/api/news")[before:]]


async def test_one_turn_first_in_line_once_the_day_after_is_over(
    enter: Enter,  # noqa: F811
) -> None:
    async with enter(EodhdNews, eodhd_news_calls=10) as world:  # One company each day.
        await scored(world.client, world.app, ticker="REP", days_ago=1)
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


async def test_one_that_fails_does_not_stay_first(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdNews, eodhd_news_calls=10) as world:
        await scored(world.client, world.app, ticker="REP", days_ago=3)
        await world.add("AHEAD", report_in=30)
        await had_a_turn(world, "AHEAD", "REP")
        await world.change(
            "UPDATE counted_requests SET asked_at = asked_at - interval '4 days', day = day - 4"
        )
        world.eodhd.status = 404
        assert await asked(world) == ["REP"]
        world.eodhd.status = 200
        await a_day_passes(world)
        assert await asked(world) == ["AHEAD"]


async def test_the_page_names_who_waits_in_the_same_order(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdNews, eodhd_news_calls=10) as world:
        await scored(world.client, world.app, ticker="REP", days_ago=3)
        await world.add("AHEAD", report_in=30)
        await had_a_turn(world, "AHEAD")
        await world.change(
            "UPDATE counted_requests SET asked_at = asked_at - interval '4 days', day = day - 4"
        )
        waiting = (await world.sources())["eodhd-news"]["allowance"]["waiting"]
        assert waiting == ["AHEAD AG"]


async def test_looking_back_by_itself_waits_for_that_turn(
    enter: Enter,  # noqa: F811
    fake: ScriptedFake,
) -> None:
    async with enter(EodhdNews, collect_daily=True) as world:
        await switch(world.client)
        await scored(world.client, world.app, days_ago=4)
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
        ({"collect_daily": True}, 7),  # It has waited for six days.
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
        await scored(world.client, world.app, days_ago=days_ago)
        assert len(await look_around(world.app)) == 1
