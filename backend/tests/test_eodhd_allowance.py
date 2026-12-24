"""The daily calls: what they allow, who comes first, and that nothing is forgotten."""

import asyncio
from itertools import pairwise
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from stockme.sources import EodhdNews, EodhdPrices
from stockme.sources.allowance import NOTHING_TODAY
from tests.eodhd import Enter, Eodhd, World, article, enter, symbol_in  # noqa: F401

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
        assert sorted(news) == sorted(2 * list(set(news)))
        assert len(set(news)) == 12
        prices = world.eodhd.asked("/api/eod")
        assert prices.count("GDAXI.INDX") + prices.count("GSPC.INDX") >= 12
        counts = [n for s in set(prices) if not s.endswith("INDX") for n in [prices.count(s)]]
        assert len(counts) == 12
        assert max(counts) - min(counts) <= 1


async def test_it_holds_across_a_restart(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdNews, eodhd_news_calls=10) as world:
        await world.add("SAP")
        await world.add("BAS")
        assert await world.collect(1) == {"eodhd-news": 0}
    async with enter(EodhdNews, eodhd_news_calls=10) as world:
        assert await world.collect(2) == {"eodhd-news": USED_UP.format("news")}
        await world.catch_up()
        assert world.eodhd.requests == []
        await world.next_day()
        await world.catch_up()
        assert world.eodhd.asked("/api/news") == ["BAS.XETRA"]


async def test_news_leave_the_calls_for_prices(enter: Enter) -> None:  # noqa: F811
    async with enter() as world:
        for ticker in ("SAP", "BAS", "IFX"):
            await world.add(ticker)
        for company in (1, 2):
            assert (await world.collect(company))["eodhd-news"] == 0
        assert await world.collect(3) == {
            "eodhd-news": USED_UP.format("news"),
            "eodhd-prices": 1,
        }


async def test_who_comes_first_for_news(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdNews, eodhd_news_calls=10) as world:
        await world.add("NONE")
        await world.add("PAST", report_in=-5)
        await world.add("AHEAD", report_in=30)
        await world.add("SOON", report_in=3)
        for _ in range(20):
            await world.catch_up()
            await world.next_day()
        asked = [symbol.split(".")[0] for symbol in world.eodhd.asked("/api/news")]
        # Everybody has a first turn, then those with a report go on alone.
        assert asked[:4] == ["AHEAD", "SOON", "NONE", "PAST"]
        assert asked[4:16] == ["AHEAD", "SOON"] * 6
        # Until the others had none for 14 days.
        assert asked[16:18] == ["NONE", "PAST"]
        assert asked[18:] == ["AHEAD", "SOON"]


def gaps(asked: list[list[str]], symbol: str) -> list[int]:
    """The days between two turns, from the first day to the last."""
    turns = [-1, *(day for day, those in enumerate(asked) if symbol in those), len(asked)]
    return [later - earlier for earlier, later in pairwise(turns)]


@pytest.mark.parametrize(
    ("reports", "news_calls", "most"),
    [
        # As many days as the spec names as the worst case for 20 companies.
        ("US", 10, 20),
        ("US", 5, 14),
        ("SAP", 10, 20),
        ("SAP", 5, 14),
        ("", 5, 14),
    ],
)
async def test_everybody_has_turns_however_the_reports_are_spread(
    enter: Enter,  # noqa: F811
    reports: str,
    news_calls: int,
    most: int,
) -> None:
    companies = [*((f"US{n}", "US") for n in range(10)), *((f"DE{n}", "DE") for n in range(9))]
    companies.append(("SAP", "DE"))
    news: list[list[str]] = []
    prices: list[list[str]] = []
    async with enter(eodhd_news_calls=news_calls) as world:
        for ticker, country in companies:
            has_report = reports and ticker.startswith(reports)
            await world.add(ticker, country, report_in=60 if has_report else None)
        for _ in range(32):
            before = len(world.eodhd.requests)
            await world.catch_up()
            today = world.eodhd.requests[before:]
            news.append([symbol_in(r) for r in today if r.url.path == "/api/news"])
            prices.append([symbol_in(r) for r in today if r.url.path != "/api/news"])
            await world.next_day()
    assert {len(those) for those in news} == {10 // news_calls}
    assert {len(those) for those in prices} == {10}
    symbols = [f"{t}.{'US' if country == 'US' else 'XETRA'}" for t, country in companies]
    for symbol in (*symbols[:-1], "SAP.US"):
        assert max(gaps(news, symbol)) <= most, symbol
    # 22 in one line, 10 a day.
    for symbol in (*symbols, "GDAXI.INDX", "GSPC.INDX"):
        assert max(gaps(prices, symbol)) <= 3, symbol


async def test_the_list_says_what_is_waiting(enter: Enter) -> None:  # noqa: F811
    async with enter(eodhd_daily_calls=6, eodhd_news_calls=3) as world:
        await world.add("NONE", "US")
        await world.add("SAP", report_in=30)
        await world.add("BAS", report_in=30)
        shown = await world.sources()
        # Three calls: both indices and the first company.
        assert shown["eodhd-prices"]["allowance"] == {
            "calls_per_day": 3,
            "spent": 0,
            "calls_per_request": 1,
            "waiting": ["SAP AG", "BAS AG"],
        }
        assert shown["eodhd-news"]["allowance"]["waiting"] == ["BAS AG", "NONE AG"]
        assert world.eodhd.requests == []
        await world.catch_up()
        for _ in range(2):
            shown = await world.sources()
            assert shown["eodhd-prices"]["allowance"]["waiting"] == ["SAP AG", "BAS AG"]
            assert shown["eodhd-news"]["allowance"] == {
                "calls_per_day": 3,
                "spent": 3,
                "calls_per_request": 3,
                "waiting": ["BAS AG", "NONE AG"],
            }
            await world.catch_up()
        assert sorted(world.eodhd.asked("/api/eod")) == ["GDAXI.INDX", "GSPC.INDX", "NONE.US"]
        await world.next_day()
        assert (await world.sources())["eodhd-prices"]["allowance"]["waiting"][-1] == "NONE AG"

    async with enter(eodhd_daily_calls=1000) as world:
        await world.catch_up()
        shown = await world.sources()
        assert [shown[name]["allowance"]["waiting"] for name in shown] == [[], []]


@pytest.mark.parametrize("calls", [1, 2, 3])
async def test_a_very_small_allowance_still_brings_prices(enter: Enter, calls: int) -> None:  # noqa: F811
    async with enter(EodhdPrices, eodhd_daily_calls=calls) as world:
        await world.add("SAP")
        for _ in range(4):
            await world.catch_up()
            await world.next_day()
        assert world.eodhd.asked("/api/eod") == ["GDAXI.INDX", "SAP.XETRA"] * 2
        # Who presses for a company gets the company, even if the index waits for longer.
        assert await world.collect() == {"eodhd-prices": 0}
        assert world.eodhd.asked("/api/eod")[4:] == ["SAP.XETRA"]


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
        (404, 5, "refused", False),
        (429, 0, "failed", True),
        (500, 0, "failed", True),
        (302, 5, "failed", True),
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
        assert await spent(world) == [("news", "SAP.US", calls, state)]
        assert len(world.eodhd.requests) == 1  # Each try can count, so there is only one.
        world.eodhd.status.clear()
        await world.catch_up()
        assert len(world.eodhd.requests) == 1 + again


async def test_when_eodhd_says_that_nothing_is_left(enter: Enter) -> None:  # noqa: F811
    async with enter(eodhd_news_calls=10) as world:
        await world.add("SAP", report_in=30)
        await world.add("BAS", report_in=30)
        world.eodhd.status["SAP.US"] = 402
        assert "has no calls left" in (await world.collect(1))["eodhd-news"]
        before = len(world.eodhd.requests)
        closed = "The source says that no calls are left. It is left alone for 6 hours"
        assert await world.collect(2) == {"eodhd-news": closed, "eodhd-prices": closed}
        await world.catch_up()
        assert len(world.eodhd.requests) == before
        shown = await world.sources()
        assert shown["eodhd-news"]["allowance"]["spent"] == 10
        assert shown["eodhd-news"]["allowance"]["waiting"] == ["SAP AG", "BAS AG"]

        # Some hours later it is tried again, once if nothing has changed.
        later = "UPDATE counted_requests SET asked_at = asked_at - interval '6 hours'"
        await world.change(later)
        world.eodhd.status[""] = 402
        world.app.state.collector.sources = world.app.state.collector.sources[:1]
        await world.catch_up()
        await world.catch_up()
        assert len(world.eodhd.requests) == before + 1
        await world.change(later)
        world.eodhd.status.clear()
        await world.catch_up()
        assert world.eodhd.asked("/api/news")[-1] == "SAP.US"
        assert (await world.sources())["eodhd-news"]["allowance"]["waiting"] == ["BAS AG"]


async def test_what_was_never_sent_costs_nothing(
    enter: Enter,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EODHD asks for an hour of patience, so the next requests stay here."""
    eodhd = Eodhd()
    real = eodhd.answer

    def limit(request: httpx.Request) -> httpx.Response:
        real(request)
        return httpx.Response(429, headers={"retry-after": "3600"})

    monkeypatch.setattr(eodhd, "answer", limit)
    async with enter(EodhdPrices, eodhd=eodhd) as world:
        for number in range(8):
            await world.add(f"T{number}")
        for _ in range(3):
            await world.catch_up()
        assert "longer pause" in (await world.collect(5))["eodhd-prices"]
        assert eodhd.asked("/api/eod") == ["GDAXI.INDX"]
        assert await spent(world) == [("prices", "GDAXI.INDX", 0, "failed")]
        shown = (await world.sources())["eodhd-prices"]["allowance"]
        assert (shown["spent"], shown["waiting"]) == (0, [])


async def test_one_refusal_with_a_long_pause_does_not_spend_the_news(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdNews, eodhd_daily_calls=200) as world:
        for number in range(5):
            await world.add(f"T{number}")
        world.app.state.collector.sources[0]._site._http._gates["eodhd.com"].block(3600)
        for number in range(1, 6):
            assert "longer pause" in (await world.collect(number))["eodhd-news"]
        assert world.eodhd.requests == []
        assert await spent(world) == []


@pytest.mark.parametrize(
    "fault",
    [httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError, httpx.LocalProtocolError],
)
async def test_the_round_ends_when_nothing_gets_out(
    enter: Enter,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    fault: type[Exception],
) -> None:
    eodhd = Eodhd()
    tries = []

    def fail(request: httpx.Request) -> httpx.Response:
        tries.append(request)
        raise fault("x")

    monkeypatch.setattr(eodhd, "answer", fail)
    async with enter(EodhdNews, eodhd=eodhd, eodhd_daily_calls=200) as world:
        for number in range(5):
            await world.add(f"T{number}")
        await world.catch_up()
        assert len(tries) == 1
        assert await spent(world) == []


async def test_an_address_that_must_not_be_used_costs_nothing(
    enter: Enter,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with enter(EodhdNews) as world:
        await world.add("SAP")
        for host in ("evil.example", "["):
            monkeypatch.setattr("stockme.sources.eodhd_news.HOST", host)
            assert "address" in (await world.collect())["eodhd-news"]
        assert world.eodhd.requests == []
        assert await spent(world) == []


async def test_a_price_is_not_asked_for_twice_a_day(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdPrices) as world:
        await world.add("SAP")
        assert await world.collect() == {"eodhd-prices": 2}
        for _ in range(11):
            assert await world.collect() == {"eodhd-prices": 0}
        assert world.eodhd.asked("/api/eod") == ["GDAXI.INDX", "SAP.XETRA"]
        await world.next_day()
        await world.collect()
        assert len(world.eodhd.requests) == 4


async def test_a_refusal_is_said_again_and_not_asked_again(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdPrices) as world:
        await world.add("SAP")
        world.eodhd.status["SAP.XETRA"] = 404
        assert "404" in (await world.collect())["eodhd-prices"]
        for _ in range(2):
            assert await world.collect() == {"eodhd-prices": NOTHING_TODAY}
        assert world.eodhd.asked("/api/eod") == ["GDAXI.INDX", "SAP.XETRA"]


@pytest.mark.parametrize("status", [403, 404])
async def test_news_that_were_refused_are_not_asked_for_again_that_day(
    enter: Enter,  # noqa: F811
    status: int,
) -> None:
    async with enter(EodhdNews, eodhd_daily_calls=100) as world:
        await world.add("SAP")
        world.eodhd.status[""] = status
        assert str(status) in (await world.collect())["eodhd-news"]
        world.eodhd.status.clear()
        assert await world.collect() == {"eodhd-news": NOTHING_TODAY}
        await world.catch_up()
        assert len(world.eodhd.requests) == 1
        await world.next_day()
        assert await world.collect() == {"eodhd-news": 0}


async def test_a_useless_answer_is_not_taken_for_a_collection(enter: Enter) -> None:  # noqa: F811
    async with enter(eodhd=Eodhd(news=[{}], prices=[{}])) as world:
        await world.add("SAP")
        first = await world.collect()
        assert "none that is usable" in first["eodhd-news"]
        assert "no usable price" in first["eodhd-prices"]
        again = {"eodhd-news": NOTHING_TODAY, "eodhd-prices": NOTHING_TODAY}
        assert await world.collect() == again
        assert len(world.eodhd.requests) == 3  # They count, unlike a refusal.
        assert [calls for _, _, calls, _ in await spent(world)].count(0) == 0
        assert await world.rows("SELECT * FROM collected_days") == []


async def test_a_missing_index_is_said_again(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdPrices) as world:
        await world.add("SAP")
        world.eodhd.status["GDAXI.INDX"] = 403
        assert "Only the prices of the DAX" in (await world.collect())["eodhd-prices"]
        assert await world.collect() == {
            "eodhd-prices": f"Only the prices of the DAX are missing: {NOTHING_TODAY}"
        }
        assert len(world.eodhd.requests) == 2


async def test_prices_that_could_not_be_stored_are_asked_for_again(
    enter: Enter,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with enter(EodhdPrices) as world:
        await world.add("SAP")
        with monkeypatch.context() as broken:
            broken.setattr("stockme.sources.eodhd_prices._keep", None)
            assert "went wrong" in (await world.collect())["eodhd-prices"]
        assert await spent(world) == [("prices", "GDAXI.INDX", 1, "open")]
        # The index had its turn, so it comes after the company.
        for new in (1, 1, 0):
            assert await world.collect() == {"eodhd-prices": new}


async def test_an_index_that_collect_now_brought_meanwhile_is_not_asked_for_again(
    enter: Enter,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with enter(EodhdPrices) as world:
        await world.add("SAP")
        source = world.app.state.collector.sources[0]
        divide = source._divide

        async def slowly(*given: Any) -> Any:
            """Somebody presses after the round has seen that the index is due."""
            line = await divide(*given)
            monkeypatch.setattr(source, "_divide", divide)
            assert await world.collect() == {"eodhd-prices": 2}
            return line

        monkeypatch.setattr(source, "_divide", slowly)
        await world.catch_up()
        assert world.eodhd.asked("/api/eod") == ["GDAXI.INDX", "SAP.XETRA"]


async def test_a_failing_index_is_asked_once_in_a_round(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdPrices, eodhd_daily_calls=100) as world:
        for number in range(5):
            await world.add(f"T{number}")
        world.eodhd.status["GDAXI.INDX"] = 500
        for round_number in (1, 2):
            await world.catch_up()
            asked = world.eodhd.asked("/api/eod")
            assert asked.count("GDAXI.INDX") == round_number
            assert len(asked) == 5 + round_number
        world.eodhd.status.clear()
        await world.catch_up()
        await world.catch_up()
        assert world.eodhd.asked("/api/eod").count("GDAXI.INDX") == 3


async def test_a_company_that_always_fails_does_not_hold_up_the_others(
    enter: Enter,  # noqa: F811
) -> None:
    async with enter(EodhdNews, eodhd_news_calls=10) as world:
        for ticker in ("BAD", "SAP", "BAS"):
            await world.add(ticker, report_in=30)
        world.eodhd.status["BAD.XETRA"] = 500
        for _ in range(3):
            await world.catch_up()
        assert world.eodhd.asked("/api/news") == ["BAD.XETRA", "SAP.US"]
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
        assert await spent(world) == [("news", "SAP.US", 5, "failed")]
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
        assert await spent(world) == [("news", "SAP.US", 5, "open")]
        task.cancel()
        await asyncio.wait([task])
        assert await spent(world) == [("news", "SAP.US", 5, "open")]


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

    async with enter(EodhdNews, Endless, eodhd=Eodhd([article()]), eodhd_news_calls=10) as world:
        for ticker in ("SAP", "BAS"):
            await world.add(ticker, report_in=30)
        await world.catch_up()
        rows = await world.rows("SELECT source, company_id FROM collected_days ORDER BY 1, 2")
        assert [tuple(row) for row in rows] == [("endless", 1), ("endless", 2), ("eodhd-news", 1)]
