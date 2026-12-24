import ast
import inspect
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

import stockme
from stockme.closing_prices import ClosingPrice, close_on, index_close_on, latest_close
from stockme.db import ROW_NEVER_CHANGES, error_code
from stockme.models import Company, Country
from stockme.sources import EodhdPrices, SourceError
from stockme.sources.eodhd import MARKETS
from stockme.sources.eodhd_prices import read_answer
from tests.eodhd import Enter, Eodhd, World, article, close, day, enter, sample  # noqa: F401
from tests.helpers import ScriptedFake, add_lineup

LONG_AGO, LATER = date(2000, 1, 1), date(2100, 1, 1)


def read(items: Any, *, is_index: bool = False) -> list[tuple[date, str, str]]:
    found = read_answer(items, LONG_AGO, LATER, is_index=is_index)
    return [(c.day, str(c.close), str(c.adjusted_close)) for c in found]


def test_real_answers_are_read() -> None:
    week = read(sample("prices"))
    assert len(week) == 8
    assert week[0] == (date(2026, 12, 14), "332.67", "332.67")
    # The close is what was paid. After a split of 4 to 1 it jumps, and only the adjusted
    # one is comparable.
    assert read(sample("split"))[1:3] == [
        (date(2020, 8, 28), "499.23", "120.8638"),
        (date(2020, 8, 31), "129.04", "124.9626"),
    ]


BAD: list[Any] = [
    None,
    5,
    [],
    {},
    *(
        close(date=at)
        for at in (None, "", 20261214, "14.12.2026", "2026-02-30", "2026-12-14T00:00")
    ),
    *(close(close=price) for price in (None, 0, -1, "100", True, 10**9, float("nan"))),
    *(close(adjusted_close=price) for price in (None, 0, float("inf"))),
]


@pytest.mark.parametrize("bad", BAD)
def test_a_bad_day_is_left_out(bad: Any, caplog: pytest.LogCaptureFixture) -> None:
    assert [found[0] for found in read([bad, close(3)])] == [day(3)]
    assert "2 days, of which left out: 1 not usable" in caplog.text


@pytest.mark.parametrize("answer", [None, {}, "x", [], [None], [close(volume=0)]])
def test_an_answer_without_any_price_is_an_error(answer: Any) -> None:
    with pytest.raises(SourceError) as caught:
        read(answer)
    assert caught.value.status == 200


def test_a_day_without_trading_has_no_close() -> None:
    """EODHD can fill a holiday with the price of the day before."""
    flat = close(2, 100, open=100, high=100, low=100, volume=0)
    normal = close(3, 100)
    assert [found[0] for found in read([flat, normal])] == [day(3)]
    # An index can have no volume on a normal day. Then only its standing still tells.
    moved = close(4, 100, open=99, high=101, low=98, volume=0)
    assert [found[0] for found in read([flat, normal, moved], is_index=True)] == [day(4), day(3)]


@pytest.mark.parametrize(
    ("country", "now", "last"),
    [
        (Country.US, "2027-01-05T22:59+00:00", date(2027, 1, 4)),
        (Country.US, "2027-01-05T23:00+00:00", date(2027, 1, 5)),
        (Country.US, "2027-01-06T00:05+00:00", date(2027, 1, 5)),
        (Country.DE, "2027-01-05T19:59+00:00", date(2027, 1, 4)),
        (Country.DE, "2027-01-05T20:00+00:00", date(2027, 1, 5)),
        (Country.DE, "2027-07-05T19:00+00:00", date(2027, 7, 5)),
    ],
)
def test_a_day_counts_once_it_is_over(country: Country, now: str, last: date) -> None:
    assert MARKETS[country].last_finished_day(datetime.fromisoformat(now)) == last


async def read_close(world: World, on: date, company: int = 1) -> ClosingPrice | None:
    async with world.app.state.sessions() as session:
        found = await session.get(Company, company)
        assert found is not None
        return await close_on(session, found, on)


async def test_from_collection_to_a_close(enter: Enter) -> None:  # noqa: F811
    eodhd = Eodhd(prices=[close(2, 101.25), close(5, 99.5, adjusted_close=98.1234)])
    async with enter(EodhdPrices, eodhd=eodhd) as world:
        started = datetime.now(UTC)
        await world.add("SAP")
        await world.add("VZ", "US")
        assert await world.collect(1) == {"eodhd-prices": 4}  # Two days, and two of the DAX.
        assert await world.collect(2) == {"eodhd-prices": 4}
        assert eodhd.asked("/api/eod") == ["GDAXI.INDX", "SAP.XETRA", "GSPC.INDX", "VZ.US"]
        last = MARKETS[Country.DE].last_finished_day(started)
        params = eodhd.requests[1].url.params
        assert params["from"] == (last - timedelta(days=360)).isoformat()
        assert params["to"] == last.isoformat()

        found = await read_close(world, day(5))
        assert found is not None
        assert (found.day, found.close, found.adjusted_close, found.currency, found.source) == (
            *(day(5), Decimal("99.5"), Decimal("98.1234")),
            *("EUR", "eodhd-prices"),
        )
        assert started < found.fetched_at < datetime.now(UTC)
        other = await read_close(world, day(5), company=2)
        assert other is not None
        assert other.currency == "USD"

        # Never the value of a neighbour, before, between or after.
        for ago in (6, 4, 3, 1, 0, -1):
            assert await read_close(world, day(ago)) is None

        async with world.app.state.sessions() as session:
            sap = await session.get(Company, 1)
            latest = await latest_close(session, sap)
            assert latest is not None
            assert (latest.day, latest.close) == (day(2), Decimal("101.25"))
            for country, currency in ((Country.DE, "EUR"), (Country.US, "USD")):
                index = await index_close_on(session, country, day(2))
                assert index is not None
                assert index.currency == currency
                assert await index_close_on(session, country, day(3)) is None


async def test_without_any_price_there_is_none(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdPrices) as world:
        await world.add("SAP")
        await world.add("VZ", "US")
        await world.collect(1)
        async with world.app.state.sessions() as session:
            assert await latest_close(session, await session.get(Company, 2)) is None
        assert await read_close(world, day(2), company=2) is None


async def test_a_changed_value_is_a_new_row(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdPrices) as world:
        await world.add("SAP")
        world.eodhd.prices = [close(2, 100.5), close(3, 99)]
        assert await world.collect() == {"eodhd-prices": 4}
        await world.next_day()
        assert await world.collect() == {"eodhd-prices": 0}
        for price in (100.7, 100.5):  # Also back to an earlier one.
            world.eodhd.prices[0] = close(2, price)
            await world.next_day()
            assert await world.collect() == {"eodhd-prices": 2}  # The index as well.
            found = await read_close(world, day(2))
            assert found is not None
            assert found.close == Decimal(str(price))
        # A dividend changes the adjusted closes of the days before it.
        world.eodhd.prices[1] = close(3, 99, adjusted_close=98.5)
        await world.next_day()
        assert await world.collect() == {"eodhd-prices": 2}
        rows = await world.rows(
            "SELECT number, close, adjusted_close FROM daily_prices WHERE company_id = 1 "
            "ORDER BY trading_day, number"
        )
        assert [(row.number, float(row.close), float(row.adjusted_close)) for row in rows] == [
            *((1, 99, 99), (2, 99, 98.5)),
            *((1, 100.5, 100.5), (2, 100.7, 100.7), (3, 100.5, 100.5)),
        ]


async def test_a_session_that_is_not_over_has_no_close(enter: Enter) -> None:  # noqa: F811
    first, last = day(10), day(3)
    days = [close(ago) for ago in (11, 10, 3, 2, 0, -1)]
    found = read_answer(days, first, last, is_index=False)
    assert [c.day for c in found] == [first, last]
    # Also if the source sends more than it was asked for. Tomorrow is not over anywhere.
    async with enter(EodhdPrices, eodhd=Eodhd(prices=[close(2), close(-1)])) as world:
        await world.add("SAP")
        assert await world.collect() == {"eodhd-prices": 2}
        assert await read_close(world, day(2)) is not None
        assert await read_close(world, day(-1)) is None


async def test_an_index_that_fails_does_not_stop_the_company(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdPrices) as world:
        await world.add("SAP")
        await world.add("BAS")
        world.eodhd.status["GDAXI.INDX"] = 403
        assert await world.collect(1) == {
            "eodhd-prices": "Only the prices of the DAX are missing: "
            "eodhd.com refused this request (status 403)"
        }
        assert await read_close(world, day(2)) is not None
        # A refusal stays one for the day, but trouble in passing is tried again.
        assert await world.collect(2) == {"eodhd-prices": 1}
        await world.next_day()
        world.eodhd.status["GDAXI.INDX"] = 500
        assert "missing" in (await world.collect(1))["eodhd-prices"]
        world.eodhd.status.clear()
        assert await world.collect(1) == {"eodhd-prices": 1}
        assert world.eodhd.asked("/api/eod").count("GDAXI.INDX") == 3


INSERT = """
    INSERT INTO daily_prices
    (company_id, index_name, source, trading_day, number, close, adjusted_close, currency,
     fetched_at)
    VALUES ({company}, {index}, 'eodhd-prices', '{day}', 7, {close}, {adjusted}, 'EUR',
        '2001-01-01')
"""


def insert(**changes: Any) -> str:
    values = {"company": 1, "index": "NULL", "day": day(2), "close": 1, "adjusted": 1}
    return INSERT.format(**{**values, **changes})


@pytest.mark.parametrize("replica", [False, True])
async def test_stored_prices_never_change(enter: Enter, replica: bool) -> None:  # noqa: F811
    async with enter(EodhdPrices) as world:
        await world.add("SAP")
        await world.collect()
        for statement in (
            "UPDATE daily_prices SET close = 1",
            "DELETE FROM daily_prices",
            "TRUNCATE daily_prices",
            "TRUNCATE companies CASCADE",
        ):
            async with world.app.state.sessions() as session:
                if replica:
                    await session.execute(text("SET session_replication_role = replica"))
                with pytest.raises(DBAPIError) as caught:
                    await session.execute(text(statement))
                assert error_code(caught.value) == ROW_NEVER_CHANGES
        # Whatever an insert says, the database sets number and time.
        async with world.app.state.sessions.begin() as session:
            if replica:
                await session.execute(text("SET session_replication_role = replica"))
            await session.execute(text(insert()))
        row = (await world.rows("SELECT * FROM daily_prices ORDER BY id DESC LIMIT 1"))[0]
        assert row.number == 2
        assert datetime.now(UTC) - row.fetched_at < timedelta(minutes=1)


@pytest.mark.parametrize(
    ("changes", "refusal"),
    [
        ({"index": "'DAX'"}, "owner"),
        ({"company": "NULL"}, "owner"),
        *(
            ({field: value}, "numbers")
            for field in ("close", "adjusted")
            for value in ("0", "-1", "'NaN'", "'Infinity'")
        ),
    ],
)
async def test_prices_that_make_no_sense_are_refused(
    enter: Enter,  # noqa: F811
    changes: dict[str, str],
    refusal: str,
) -> None:
    async with enter(EodhdPrices) as world:
        await world.add("SAP")
        with pytest.raises(DBAPIError, match=refusal):
            await world.change(insert(**changes))


async def test_too_few_prices_leave_no_trace_with_an_agent(
    enter: Enter,  # noqa: F811
    fake: ScriptedFake,
) -> None:
    traces = ("7391.55", "7391", "eodhd-prices", "closing", "gdaxi")
    async with enter(eodhd=Eodhd([article()], [close(2, 7391.55)])) as world:
        event_id = await world.add_report(await world.add("SAP"), 30)
        assert await world.collect() == {"eodhd-news": 1, "eodhd-prices": 2}
        lineup_id = await add_lineup(
            world.client, "filings", "news", "numbers", "bull", "bear", "judge"
        )
        response = await world.client.post(
            f"/api/events/{event_id}/runs", json={"lineup_id": lineup_id}
        )
        run = response.json()
        await world.app.state.runner.wait(run["id"])
        seen = [f"{p.system}\n{p.user}\n{p.schema}" for p in fake.prompts]
        assert len(seen) >= 6
        assert any("What happened 1 times." in prompt for prompt in seen)
        for table in ("source_documents", "run_documents", "agent_calls", "run_agents"):
            seen += [row[0] for row in await world.rows(f"SELECT t::text FROM {table} t")]
        seen.append(json.dumps((await world.client.get(f"/api/runs/{run['id']}")).json()))
    for words in seen:
        for trace in traces:
            assert trace not in words.lower()


def test_only_the_price_history_brings_prices_to_agents() -> None:
    """What cannot be imported cannot slip into a prompt with a later change."""
    package = Path(inspect.getfile(stockme)).parent
    may = {
        package / "sources" / name
        for name in ("__init__.py", "eodhd_prices.py", "price_history.py")
    }
    paths = {*(package / "forecasting").glob("*.py"), *(package / "sources").glob("*.py")} - may
    assert len(paths) > 15
    for path in paths:
        code = path.read_text()
        for node in ast.walk(ast.parse(code)):
            if isinstance(node, ast.Import | ast.ImportFrom):
                names = [alias.name for alias in node.names]
                module = getattr(node, "module", None) or ""
                assert not {"closing_prices", "eodhd_prices", "EodhdPrices"} & {
                    part for name in (module, *names) for part in name.split(".")
                }, path
        assert "daily_prices" not in code and "DailyPrice" not in code, path
