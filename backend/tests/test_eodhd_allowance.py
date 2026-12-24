"""The daily calls: what they allow, who comes first, and that nothing is forgotten."""

import asyncio
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from stockme.sources import EodhdNews, EodhdPrices
from tests.eodhd import Enter, Eodhd, World, article, enter  # noqa: F401

USED_UP = "The calls for {} are used up for today. New ones come at 00:00 UTC"


async def spent(world: World) -> list[tuple[str, str, int, str]]:
    rows = await world.rows(
        "SELECT purpose, symbol, calls, state FROM counted_requests ORDER BY id"
    )
    return [(row.purpose, row.symbol, row.calls, row.state) for row in rows]


async def test_the_free_plan_is_never_exceeded_and_everybody_has_a_turn(
    enter: Enter,  # noqa: F811
) -> None:
    tickers = [f"T{number}" for number in range(12)]
    async with enter() as world:
        for ticker in tickers:
            await world.add(ticker, "DE" if ticker < "T6" else "US", report_in=30)
        for _ in range(12):
            for _ in range(3):  # Every hour nothing more happens.
                await world.catch_up()
            rows = await world.rows(
                "SELECT purpose, sum(calls) AS calls FROM counted_requests "
                "WHERE day = (now() AT TIME ZONE 'UTC')::date GROUP BY 1 ORDER BY 1"
            )
            assert [tuple(row) for row in rows] == [("news", 10), ("prices", 10)]
            await world.next_day()
        news = world.eodhd.asked("/api/news")
        assert len(news) == len(set(news)) == 12
        prices = world.eodhd.asked("/api/eod")
        assert prices.count("GDAXI.INDX") + prices.count("GSPC.INDX") >= 12
        counts = [n for s in set(prices) if not s.endswith("INDX") for n in [prices.count(s)]]
        assert len(counts) == 12
        assert max(counts) - min(counts) <= 1


async def test_it_holds_across_a_restart(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdNews) as world:
        await world.add("SAP")
        await world.add("BAS")
        assert await world.collect(1) == {"eodhd-news": 0}
    async with enter(EodhdNews) as world:
        assert await world.collect(2) == {"eodhd-news": USED_UP.format("news")}
        await world.catch_up()
        assert world.eodhd.requests == []
        await world.next_day()
        await world.catch_up()
        assert world.eodhd.asked("/api/news") == ["BAS.XETRA"]


async def test_news_leave_the_calls_for_prices(enter: Enter) -> None:  # noqa: F811
    async with enter(eodhd_news_calls=5) as world:
        for ticker in ("SAP", "BAS", "IFX"):
            await world.add(ticker)
        for company in (1, 2):
            assert (await world.collect(company))["eodhd-news"] == 0
        assert await world.collect(3) == {
            "eodhd-news": USED_UP.format("news"),
            "eodhd-prices": 1,
        }


async def test_who_comes_first(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdNews) as world:
        await world.add("NONE")
        await world.add("PAST", report_in=-5)
        await world.add("AHEAD", report_in=30)
        await world.add("SOON", report_in=3)
        order = ["AHEAD.XETRA", "SOON.XETRA"]
        for _ in range(4):
            await world.catch_up()
            await world.next_day()
        assert world.eodhd.asked("/api/news") == order * 2
        # Without a report ahead they come when there is something left.
        world.app.state.collector.sources[0]._share.calls_per_day = 40
        await world.catch_up()
        assert world.eodhd.asked("/api/news")[4:] == [*order, "NONE.XETRA", "PAST.XETRA"]


async def test_the_list_says_what_is_waiting(enter: Enter) -> None:  # noqa: F811
    async with enter(eodhd_daily_calls=6, eodhd_news_calls=3) as world:
        await world.add("NONE", "US")
        await world.add("SAP", report_in=30)
        await world.add("BAS", report_in=30)
        shown = await world.sources()
        # Three calls: the DAX, SAP and BASF. Then the S&P 500 and the one without a report.
        assert shown["eodhd-prices"]["allowance"] == {
            "calls_per_day": 3,
            "spent": 0,
            "calls_per_request": 1,
            "waiting": ["S&P 500", "NONE AG"],
        }
        assert shown["eodhd-news"]["allowance"]["waiting"] == ["BAS AG", "NONE AG"]
        assert world.eodhd.requests == []
        await world.catch_up()
        for _ in range(2):
            shown = await world.sources()
            assert shown["eodhd-prices"]["allowance"]["waiting"] == ["S&P 500", "NONE AG"]
            assert shown["eodhd-news"]["allowance"] == {
                "calls_per_day": 3,
                "spent": 3,
                "calls_per_request": 3,
                "waiting": ["BAS AG", "NONE AG"],
            }
            await world.catch_up()
        assert world.eodhd.asked("/api/eod") == ["GDAXI.INDX", "SAP.XETRA", "BAS.XETRA"]

    async with enter(eodhd_daily_calls=1000) as world:
        await world.catch_up()
        shown = await world.sources()
        assert [shown[name]["allowance"]["waiting"] for name in shown] == [[], []]


async def test_an_allowance_smaller_than_one_request(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdNews, eodhd_daily_calls=19, eodhd_news_calls=11) as world:
        await world.add("SAP", report_in=30)
        assert await world.collect() == {
            "eodhd-news": "The daily allowance is too small for news: one request takes 11 calls, "
            "and 10 a day are set aside"
        }
        assert (await world.sources())["eodhd-news"]["allowance"]["waiting"] == ["SAP AG"]
        assert world.eodhd.requests == []


@pytest.mark.parametrize(
    ("status", "calls", "state", "again"),
    [
        (401, 0, "failed", True),
        (403, 0, "refused", False),
        (404, 10, "refused", False),
        (429, 0, "failed", True),
        (500, 0, "failed", True),
        (302, 10, "failed", False),
        (402, 0, "used_up", False),
    ],
)
async def test_what_a_failure_counts(
    enter: Enter,  # noqa: F811
    status: int,
    calls: int,
    state: str,
    again: bool,
) -> None:
    async with enter(EodhdNews) as world:
        await world.add("SAP", report_in=30)
        world.eodhd.status[""] = status
        assert "eodhd.com" in str(await world.collect()) or status == 302
        assert await spent(world) == [("news", "SAP.XETRA", calls, state)]
        assert len(world.eodhd.requests) == 1  # Each try can count, so there is only one.
        world.eodhd.status.clear()
        await world.catch_up()
        assert len(world.eodhd.requests) == 1 + again


async def test_when_eodhd_says_that_nothing_is_left(enter: Enter) -> None:  # noqa: F811
    async with enter() as world:
        await world.add("SAP", report_in=30)
        await world.add("BAS", report_in=30)
        world.eodhd.status["SAP.XETRA"] = 402
        assert "has no calls left" in (await world.collect(1))["eodhd-news"]
        before = len(world.eodhd.requests)
        assert await world.collect(2) == {
            "eodhd-news": USED_UP.format("news"),
            "eodhd-prices": USED_UP.format("prices"),
        }
        assert len(world.eodhd.requests) == before
        shown = await world.sources()
        assert shown["eodhd-news"]["allowance"]["spent"] == 10
        assert shown["eodhd-news"]["allowance"]["waiting"] == ["SAP AG", "BAS AG"]


async def test_a_company_that_always_fails_does_not_hold_up_the_others(
    enter: Enter,  # noqa: F811
) -> None:
    async with enter(EodhdNews) as world:
        for ticker in ("BAD", "SAP", "BAS"):
            await world.add(ticker, report_in=30)
        world.eodhd.status["BAD.XETRA"] = 500
        for _ in range(3):
            await world.catch_up()
        assert world.eodhd.asked("/api/news") == ["BAD.XETRA", "SAP.XETRA"]
        await world.next_day()
        await world.catch_up()
        assert world.eodhd.asked("/api/news")[2:] == ["BAS.XETRA"]


async def test_a_request_without_an_answer_counts(
    enter: Enter,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    eodhd = Eodhd()

    def lost(request: httpx.Request) -> httpx.Response:
        eodhd.requests.append(request)
        raise httpx.ReadError("x")

    monkeypatch.setattr(eodhd, "answer", lost)
    async with enter(EodhdNews, eodhd=eodhd) as world:
        await world.add("SAP")
        assert "connection" in (await world.collect())["eodhd-news"]
        assert await spent(world) == [("news", "SAP.XETRA", 10, "failed")]
        assert len(eodhd.requests) == 1


async def test_a_request_counts_before_it_is_sent(
    enter: Enter,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """So a service that stops in between cannot forget it."""
    async with enter(EodhdNews) as world:
        await world.add("SAP")
        begun = asyncio.Event()

        async def hang(*_: Any) -> Any:
            begun.set()
            await asyncio.sleep(60)

        source = world.app.state.collector.sources[0]
        monkeypatch.setattr(source._site, "json", hang)
        task = asyncio.create_task(world.collect())
        await begun.wait()
        assert await spent(world) == [("news", "SAP.XETRA", 10, "open")]
        task.cancel()
        await asyncio.wait([task])
        assert await spent(world) == [("news", "SAP.XETRA", 10, "open")]


async def test_many_at_once_do_not_exceed_it(enter: Enter) -> None:  # noqa: F811
    async with enter(eodhd_daily_calls=8, eodhd_news_calls=1) as world:
        for number in range(10):
            await world.add(f"T{number}")
        await asyncio.gather(*(world.collect(number) for number in range(1, 11)))
        assert len(world.eodhd.asked("/api/news")) == 4
        prices = world.eodhd.asked("/api/eod")
        assert len(prices) == 4
        assert prices.count("GDAXI.INDX") == 1


async def test_without_a_key_both_are_off(enter: Enter) -> None:  # noqa: F811
    for key in (None, SecretStr(" ")):
        async with enter(eodhd_api_key=key) as world:
            for source in (await world.sources()).values():
                assert not source["usable"]
                assert source["problem"] == "Set EODHD_API_KEY to use this source"
                assert source["allowance"] is None
                assert source["countries"] == ["DE", "US"]


async def test_the_other_sources_go_on_when_it_is_used_up(enter: Enter) -> None:  # noqa: F811
    class Endless(EodhdPrices):
        name = "endless"

        async def next_up(self, missing: Any, sessions: Any) -> Any:
            return missing

        async def collect(self, company: Any, sessions: Any) -> int:
            return 1

    async with enter(EodhdNews, Endless, eodhd=Eodhd([article()])) as world:
        for ticker in ("SAP", "BAS"):
            await world.add(ticker, report_in=30)
        await world.catch_up()
        rows = await world.rows("SELECT source, company_id FROM collected_days ORDER BY 1, 2")
        assert [tuple(row) for row in rows] == [("endless", 1), ("endless", 2), ("eodhd-news", 1)]
