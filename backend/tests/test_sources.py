import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, ClassVar, Self

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError

from stockme.config import Settings
from stockme.db import ROW_NEVER_CHANGES, SessionFactory, error_code
from stockme.main import create_app
from stockme.models import Company, Country
from stockme.sources import (
    Document,
    DocumentSource,
    Http,
    Kind,
    Site,
    Source,
    SourceError,
    end_of_day,
    filled,
    plain_text,
)
from tests.helpers import ScriptedFake, add_event, add_lineup, document, start_run
from tests.test_runs import outage

KEY = "very-secret"
HOST = "news.example"
NOW = datetime.now(UTC)
BOTH = frozenset(Country)


class MadeUp(DocumentSource):
    """What a real connector looks like, with a key, a host and items in HTML."""

    name = "made-up"
    needs = "OPENROUTER_API_KEY"  # Borrowed, because no other key exists yet.
    countries = BOTH
    daily = True

    def __init__(self, site: Site) -> None:
        self._site = site

    @classmethod
    def from_settings(cls, settings: Settings, http: Http) -> Self | None:
        key = filled(settings.openrouter_api_key)
        return cls(http.only({HOST: 0.0}, {"X-Key": key})) if key else None

    async def fetch(
        self, company: Company, since: datetime, known: frozenset[str]
    ) -> AsyncIterator[Document]:
        for item in await self._site.json(f"https://{HOST}/items", {"symbol": company.ticker}):
            if item["kind"] == Kind.FILING and item["id"] in known:
                continue
            yield Document(
                source_id=item["id"],
                kind=Kind(item["kind"]),
                title=item["title"],
                url=item["url"],
                text=await plain_text(item["html"]),
                published_at=datetime.fromisoformat(item["at"]),
            )


class Broken(Source):
    name = "broken"
    needs = "BROKEN_KEY"
    countries = BOTH
    fault: ClassVar[Exception] = SourceError("broken.example is limiting the number of requests")

    @classmethod
    def from_settings(cls, settings: Settings, http: Http) -> Self | None:
        return cls()

    async def collect(self, company: Company, sessions: SessionFactory) -> int:
        raise self.fault


class OnlyUS(Broken):
    name = "only-us"
    countries = frozenset({Country.US})


def item(number: int = 1, *, days_ago: float = 1, **changes: Any) -> dict[str, Any]:
    return {
        "id": f"n{number}",
        "kind": "news",
        "title": f"Item {number}",
        "url": f"https://{HOST}/{number}",
        "html": f"<p>Sales &amp; profit rose by {number}%.</p>",
        "at": (NOW - timedelta(days=days_ago)).isoformat(),
        **changes,
    }


@dataclass
class World:
    app: FastAPI
    client: AsyncClient
    items: list[Any]
    requests: list[httpx.Request]
    status: int = 200

    async def collect(self, company_id: int = 1) -> list[dict[str, Any]]:
        response = await self.client.post(f"/api/companies/{company_id}/collect")
        assert response.status_code == 200, response.text
        outcomes: list[dict[str, Any]] = response.json()
        return outcomes

    async def collected(self) -> int:
        """How many items were new, for a world with nothing but the made-up source."""
        (outcome,) = await self.collect()
        assert outcome["error"] is None
        new: int = outcome["new"]
        return new

    async def rows(self, statement: str) -> list[Any]:
        async with self.app.state.sessions() as session:
            return list(await session.execute(text(statement)))

    async def run(self, event_id: int) -> httpx.Response:
        lineup_id = await add_lineup(self.client, "judge")
        return await self.client.post(f"/api/events/{event_id}/runs", json={"lineup_id": lineup_id})


Enter = Callable[..., Any]


@pytest.fixture
def enter(settings: Settings, fake: ScriptedFake) -> Enter:
    @asynccontextmanager
    async def world(*kinds: type[Source], **changes: Any) -> AsyncIterator[World]:
        items: list[Any] = []
        requests: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(it.status, text=json.dumps(items))

        changed = settings.model_copy(update={"openrouter_api_key": SecretStr(KEY), **changes})
        http = Http(httpx.MockTransport(answer), pauses=(0.0, 0.0))
        app = create_app(changed, {"fake": fake}, http, kinds or (MadeUp,))
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client,
        ):
            it = World(app, client, items, requests)
            yield it

    return world


async def test_from_collection_to_a_run_with_its_documents(
    enter: Enter, fake: ScriptedFake
) -> None:
    async with enter() as world:
        event_id = await add_event(world.client)
        world.items += [item(1, days_ago=3), item(2, days_ago=2, kind="filing")]
        assert await world.collect() == [{"source": "made-up", "new": 2, "error": None}]
        assert world.requests[0].url.params["symbol"] == "EXA"
        assert world.requests[0].headers["x-key"] == KEY

        response = await world.run(event_id)
        assert response.status_code == 202, response.text
        run = response.json()
        assert [(d["name"], d["title"]) for d in run["documents"]] == [
            ("D1", "Item 2"),
            ("D2", "Item 1"),
        ]
        assert run["left_out"] == []
        await world.app.state.runner.wait(run["id"])
        done = (await world.client.get(f"/api/runs/{run['id']}")).json()
        assert done["status"] == "done"
        assert "Sales & profit rose by 1%." in fake.prompts[0].user


async def test_the_same_item_is_stored_once_and_an_edit_beside_it(enter: Enter) -> None:
    async with enter() as world:
        event_id = await add_event(world.client)
        world.items.append(item(days_ago=5))
        assert await world.collected() == 1
        world.items[0]["at"] = NOW.isoformat()  # Another time alone is not an edit.
        assert await world.collected() == 0

        versions = "SELECT version, text, published_at, fetched_at FROM source_documents ORDER BY 1"
        for html in ("Edited.", "Edited.", "<p>Sales &amp; profit rose by 1%.</p>"):
            world.items[0]["html"] = html
            await world.collected()
        first, edited, reverted = await world.rows(versions)
        assert first.published_at == NOW - timedelta(days=5)
        assert edited.text == "Edited."
        assert edited.published_at == edited.fetched_at > NOW
        # Going back to the first text is an edit as well.
        assert (reverted.version, reverted.text) == (3, first.text)

        # A run gets the newest version only, dated when it was fetched.
        (shown,) = (await world.run(event_id)).json()["documents"]
        assert datetime.fromisoformat(shown["published_at"]) == reverted.fetched_at


async def store(world: World, number: int, at: str, version: int = 1, words: str = "x") -> None:
    async with world.app.state.sessions.begin() as session:
        await session.execute(
            text(
                "INSERT INTO source_documents (company_id, source, source_id, version, kind, "
                "title, url, text, published_at, fetched_at) VALUES (1, 'made-up', :id, :version, "
                f"'news', :title, 'https://x.example', :words, {at}, {at})"
            ),
            {
                "id": str(number),
                "version": version,
                "title": f"{number}.{version}",
                "words": words,
            },
        )


async def test_an_edit_after_the_start_is_not_seen_early(enter: Enter) -> None:
    async with enter() as world:
        event_id = await add_event(world.client)
        await store(world, 1, "now() - interval '2 days'")
        await store(world, 1, "now() + interval '1 hour'", version=2)
        await store(world, 2, "now() + interval '1 second'")
        run = (await world.run(event_id)).json()
        assert [d["title"] for d in run["documents"]] == ["1.1"]
        assert run["left_out"] == []


async def test_the_newest_version_counts_even_if_its_date_is_older(enter: Enter) -> None:
    # The first version carries the end of its day, the edit the time of its fetch.
    async with enter() as world:
        event_id = await add_event(world.client)
        await store(world, 1, "now() - interval '1 hour'")
        await store(world, 1, "now() - interval '3 hours'", version=2)
        run = (await world.run(event_id)).json()
        assert [d["title"] for d in run["documents"]] == ["1.2"]


async def test_only_documents_since_the_last_report_count(enter: Enter) -> None:
    async with enter() as world:
        event_id = await add_event(world.client)
        await store(world, 1, "now() - interval '119 days'")
        await store(world, 2, "now() - interval '121 days'")
        titles = [d["title"] for d in (await world.run(event_id)).json()["documents"]]
        assert titles == ["1.1"]  # Without an earlier report, 120 days.

        async def add_report(period: str, days: float) -> int:
            body = {
                "period": period,
                "report_at": (NOW + timedelta(days=days)).isoformat(),
                "eps_basis": "ifrs",
                "currency": "EUR",
            }
            response = await world.client.post("/api/companies/1/events", json=body)
            event: int = response.json()["id"]
            return event

        await add_report("2026-Q2", -200)
        run = (await world.run(event_id)).json()
        assert [d["title"] for d in run["documents"]] == ["1.1", "2.1"]
        await add_report("2026-Q4", -50)
        refused = await world.run(event_id)
        assert refused.status_code == 409
        assert "No stored document" in refused.json()["detail"]
        assert "/api/companies/1/collect" in refused.json()["detail"]

        # A report that is still to come has not published anything yet.
        await store(world, 3, "now() - interval '1 day'")
        later = await add_report("2027-Q2", 120)
        assert [d["title"] for d in (await world.run(later)).json()["documents"]] == ["3.1"]


async def test_what_does_not_fit_is_left_out_and_named(enter: Enter) -> None:
    async with enter() as world:
        event_id = await add_event(world.client)
        await store(world, 1, "now() - interval '1 day'", words="ü" * 25_000)
        await store(world, 2, "now() - interval '2 days'", words="x" * 20_000)
        await store(world, 3, "now() - interval '3 days'", words="x" * 5_000)
        run = (await world.run(event_id)).json()
        assert [d["title"] for d in run["documents"]] == ["1.1", "3.1"]
        assert [d["title"] for d in run["left_out"]] == ["2.1"]

        # A flood of news leaves the filings their own room.
        world.items.append(item(kind="filing", days_ago=4, html="x" * 200_000))
        await world.collected()
        run = (await world.run(event_id)).json()
        assert [d["title"] for d in run["documents"]] == ["1.1", "3.1", "Item 1"]


async def test_documents_that_are_all_too_long(enter: Enter) -> None:
    async with enter() as world:
        event_id = await add_event(world.client)
        await store(world, 1, "now() - interval '1 day'", words="x" * 60_000)
        refused = await world.run(event_id)
        assert refused.status_code == 409
        assert "too long" in refused.json()["detail"]


async def test_documents_in_the_request_are_used_alone(enter: Enter) -> None:
    async with enter() as world:
        event_id = await add_event(world.client)
        await store(world, 1, "now() - interval '1 day'")
        run = await start_run(world.client, event_id, "judge", documents=[document()])
        assert [d["title"] for d in run["documents"]] == ["Quarterly report"]
        assert run["left_out"] == []


@pytest.mark.parametrize("replica", [False, True])
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE source_documents SET text = 'Something else'",
        "UPDATE source_documents SET published_at = published_at - interval '1 day'",
        "DELETE FROM source_documents",
        "TRUNCATE source_documents",
        "TRUNCATE companies CASCADE",
        "INSERT INTO source_documents OVERRIDING SYSTEM VALUE SELECT * FROM source_documents "
        "ON CONFLICT (id) DO UPDATE SET text = 'Something else'",
    ],
)
async def test_stored_documents_never_change(enter: Enter, statement: str, replica: bool) -> None:
    async with enter() as world:
        await add_event(world.client)
        await store(world, 1, "now()")
        async with world.app.state.sessions() as session:
            if replica:
                await session.execute(text("SET session_replication_role = replica"))
            with pytest.raises(DBAPIError) as caught:
                await session.execute(text(statement))
            assert error_code(caught.value) == ROW_NEVER_CHANGES


async def test_an_edit_cannot_be_dated_back(enter: Enter) -> None:
    async with enter() as world:
        await add_event(world.client)
        await store(world, 1, "now()")
        with pytest.raises(DBAPIError, match="edit_date"):
            async with world.app.state.sessions.begin() as session:
                await session.execute(
                    text(
                        "INSERT INTO source_documents (company_id, source, source_id, version, "
                        "kind, title, url, text, published_at) SELECT company_id, source, "
                        "source_id, 2, kind, title, url, 'New', now() - interval '1 day' "
                        "FROM source_documents"
                    )
                )


async def test_items_that_make_no_sense_are_not_stored(enter: Enter) -> None:
    async with enter() as world:
        await add_event(world.client)
        world.items += [
            item(1, at="1970-01-01T00:00:00+00:00"),
            item(2, html="<p> </p>"),
            item(3, url="javascript:alert(1)"),
            item(4, title=" "),
            item(5, title="A\x00B\ud800 " + "x" * 400, html="C\x00D\ud800"),
        ]
        assert await world.collected() == 1
        ((title, words),) = await world.rows("SELECT title, text FROM source_documents")
        assert title.startswith("AB? x")
        assert len(title) == 300
        assert words == "CD?"


async def test_two_collections_at_once_store_everything_once(enter: Enter) -> None:
    async with enter() as world:
        await add_event(world.client)
        world.items += [item(number) for number in range(1, 11)]
        results = await asyncio.gather(*(world.collected() for _ in range(4)))
        assert sum(results) == 10


async def test_one_failing_source_does_not_stop_the_others(enter: Enter) -> None:
    async with enter(Broken, MadeUp, OnlyUS) as world:
        await add_event(world.client)
        world.items.append(item())
        assert await world.collect() == [
            {"source": "broken", "new": None, "error": str(Broken.fault)},
            {"source": "made-up", "new": 1, "error": None},
        ]


async def test_what_came_before_an_error_stays(enter: Enter) -> None:
    async with enter() as world:
        await add_event(world.client)
        world.items += [item(1), {"id": KEY}]
        (outcome,) = await world.collect()
        assert "inside the service" in outcome["error"]
        assert len(await world.rows("SELECT FROM source_documents")) == 1
        assert await world.rows("SELECT FROM collected_days") == []


async def test_errors_and_logs_keep_secrets(
    enter: Enter, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Broken, "fault", ValueError(f"What the source wrote, with {KEY}"))
    with caplog.at_level(logging.INFO):
        async with enter(Broken, MadeUp) as world:
            await add_event(world.client)
            world.status = 401
            world.items.append(KEY)
            outcomes = await world.collect()
            shown = (await world.client.get("/api/sources")).text
    assert outcomes[1]["error"] == f"{HOST} refused the key (status 401)"
    assert "ValueError" in caplog.text  # Enough to find the fault.
    assert "in collect" in caplog.text
    assert KEY not in caplog.text + json.dumps(outcomes) + shown


async def test_a_silent_source_runs_into_the_time_limit(
    enter: Enter, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def hang(*_: Any) -> int:
        await asyncio.sleep(60)
        return 0

    monkeypatch.setattr(Broken, "collect", hang)
    async with enter(Broken) as world:
        await add_event(world.client)
        world.app.state.collector.time_limit = 0.05
        assert "Not finished" in (await world.collect())[0]["error"]


async def test_the_list_says_why_a_source_is_off(enter: Enter) -> None:
    async with enter(MadeUp, OnlyUS, openrouter_api_key=SecretStr(" ")) as world:
        assert (await world.client.get("/api/sources")).json() == [
            {
                "name": "made-up",
                "usable": False,
                "problem": "Set OPENROUTER_API_KEY to use this source",
                "daily": False,
                "countries": ["DE", "US"],
            },
            {
                "name": "only-us",
                "usable": True,
                "problem": None,
                "daily": False,
                "countries": ["US"],
            },
        ]
        await add_event(world.client)
        refused = await world.client.post("/api/companies/1/collect")
        assert refused.status_code == 409
        assert "GET /api/sources" in refused.json()["detail"]


async def test_collect_requests_that_are_refused(enter: Enter) -> None:
    async with enter() as world:
        await add_event(world.client)
        assert (await world.client.post("/api/companies/999/collect")).status_code == 404
        foreign = await world.client.post(
            "/api/companies/1/collect", headers={"origin": "https://evil.example"}
        )
        assert foreign.status_code == 403
        assert world.requests == []


async def until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(10):
        while not condition():  # noqa: ASYNC110  (polling is enough for a test)
            await asyncio.sleep(0.01)


async def add_companies(world: World) -> None:
    """EXA and US1 have an event ahead, OLD only one in the past, NEW none."""
    await add_event(world.client)
    for ticker, country in (("US1", "US"), ("OLD", "US"), ("NEW", "US")):
        await world.client.post(
            "/api/companies", json={"name": ticker, "ticker": ticker, "country": country}
        )
    for company_id, days in ((2, 5), (3, -5)):
        await world.client.post(
            f"/api/companies/{company_id}/events",
            json={
                "period": "2027-Q1",
                "report_at": (NOW + timedelta(days=days)).isoformat(),
                "eps_basis": "gaap",
                "currency": "USD",
            },
        )


def asked_for(world: World) -> list[str]:
    return [request.url.params["symbol"] for request in world.requests]


async def test_a_day_is_collected_once_also_after_a_restart(enter: Enter) -> None:
    async with enter(MadeUp, OnlyUS) as world:
        await add_companies(world)
        assert world.requests == []  # Nothing happens unless it is switched on.

    async def days(world: World) -> int:
        return len(await world.rows("SELECT FROM collected_days"))

    async with enter(MadeUp, OnlyUS, collect_daily=True) as world:
        shown = (await world.client.get("/api/sources")).json()
        assert [source["daily"] for source in shown] == [True, False]
        await until(lambda: len(world.requests) == 2)
        assert asked_for(world) == ["EXA", "US1"]
        async with asyncio.timeout(10):
            while await days(world) < 2:  # noqa: ASYNC110
                await asyncio.sleep(0.01)

    async with enter(collect_daily=True) as world:
        await asyncio.sleep(0.3)
        assert world.requests == []
        # The next day it starts again.
        async with world.app.state.sessions.begin() as session:
            await session.execute(text("UPDATE collected_days SET day = day - 1"))
    async with enter(collect_daily=True) as world:
        await until(lambda: len(world.requests) == 2)


async def test_a_failed_day_is_tried_again(enter: Enter) -> None:
    async with enter() as world:
        await add_companies(world)
        world.status = 403
        collector = world.app.state.collector
        collector.check_every = 0.02
        collector.start_daily()
        await until(lambda: asked_for(world).count("US1") >= 2)
        world.status = 200
        await until(lambda: asked_for(world).count("US1") >= 3)
        await asyncio.sleep(0.1)
        before = len(world.requests)
        await asyncio.sleep(0.1)
        assert len(world.requests) == before


async def test_the_daily_job_outlives_the_database(
    enter: Enter, server: URL, database: URL
) -> None:
    async with enter() as world:
        await add_companies(world)
        collector = world.app.state.collector
        collector.check_every = 0.05
        async with outage(server, database):
            collector.start_daily()
            await asyncio.sleep(0.3)
            assert world.requests == []
        await until(lambda: "US1" in asked_for(world))


async def test_shutdown_stops_a_collection_at_once(
    enter: Enter, monkeypatch: pytest.MonkeyPatch
) -> None:
    begun = asyncio.Event()

    async def hang(*_: Any) -> int:
        begun.set()
        await asyncio.sleep(60)
        return 0

    monkeypatch.setattr(MadeUp, "collect", hang)
    async with asyncio.timeout(5):
        async with enter() as world:
            await add_companies(world)
            world.app.state.collector.start_daily()
            await begun.wait()
    # The day is not marked, so the next start collects it.
    assert await world.rows("SELECT FROM collected_days") == []
    await world.app.state.sessions.kw["bind"].dispose()


@pytest.mark.parametrize(
    ("day", "zone", "end"),
    [
        (date(2027, 1, 5), "America/New_York", datetime(2027, 1, 6, 5, tzinfo=UTC)),
        # The clocks change on this day.
        (date(2027, 3, 28), "Europe/Berlin", datetime(2027, 3, 28, 22, tzinfo=UTC)),
    ],
)
def test_a_day_counts_from_its_end(day: date, zone: str, end: datetime) -> None:
    assert end_of_day(day, zone) == end
