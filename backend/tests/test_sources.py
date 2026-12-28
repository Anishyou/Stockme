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
from sqlalchemy import URL, Date, cast, literal, text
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
    collector,
    end_of_day,
    filled,
    plain_text,
)
from stockme.sources.names import names_company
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


async def store(
    world: World, number: int, at: str, version: int = 1, words: str = "x", company: int = 1
) -> None:
    async with world.app.state.sessions.begin() as session:
        if version > 1:  # Otherwise the database would not take a date of our choice.
            await session.execute(
                text("ALTER TABLE source_documents DISABLE TRIGGER source_documents_date")
            )
        await session.execute(
            text(
                "INSERT INTO source_documents (company_id, source, source_id, version, kind, "
                "title, url, text, published_at, fetched_at) VALUES (:company, 'made-up', :id, "
                f":version, 'news', :title, 'https://x.example', :words, {at}, {at})"
            ),
            {
                "company": company,
                "id": str(number),
                "version": version,
                "title": f"{number}.{version}",
                "words": words,
            },
        )
        if version > 1:
            await session.execute(
                text("ALTER TABLE source_documents ENABLE ALWAYS TRIGGER source_documents_date")
            )


async def add_report(world: World, period: str, days: float, company: int = 1) -> int:
    body = {
        "period": period,
        "report_at": (NOW + timedelta(days=days)).isoformat(),
        "eps_basis": "ifrs",
        "currency": "EUR",
    }
    response = await world.client.post(f"/api/companies/{company}/events", json=body)
    assert response.status_code == 201, response.text
    event_id: int = response.json()["id"]
    return event_id


async def titles(world: World, event_id: int) -> list[str]:
    response = await world.run(event_id)
    assert response.status_code == 202, response.text
    return [document["title"] for document in response.json()["documents"]]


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
        assert await titles(world, event_id) == ["1.1"]  # Without an earlier report, 120 days.

        await add_report(world, "2026-Q2", -200)
        assert await titles(world, event_id) == ["1.1", "2.1"]
        await add_report(world, "2026-Q4", -50)
        refused = await world.run(event_id)
        assert refused.status_code == 409
        assert "No stored document" in refused.json()["detail"]
        assert "/api/companies/1/collect" in refused.json()["detail"]

        # A report that is still to come has not published anything yet.
        await store(world, 3, "now() - interval '1 day'")
        later = await add_report(world, "2027-Q2", 120)
        assert await titles(world, later) == ["3.1"]


async def test_the_last_report_itself_counts(enter: Enter) -> None:
    # Dated at the time of its event, minutes before it, the evening before, and too early.
    async with enter() as world:
        event_id = await add_event(world.client)
        await add_report(world, "2026-Q4", -50)
        reported = f"timestamptz '{(NOW - timedelta(days=50)).isoformat()}'"
        for number, before in enumerate(("0 minutes", "5 minutes", "20 hours", "49 hours"), 1):
            await store(world, number, f"{reported} - interval '{before}'")
        assert await titles(world, event_id) == ["1.1", "2.1", "3.1"]


async def test_a_run_gets_nothing_of_another_company(enter: Enter) -> None:
    async with enter() as world:
        first = await add_event(world.client)
        body = {"name": "Other", "ticker": "OTH", "country": "DE"}
        assert (await world.client.post("/api/companies", json=body)).json()["id"] == 2
        second = await add_report(world, "2027-Q1", 20, company=2)
        # The last reports: 60 days ago for the first company, 10 for the second.
        await add_report(world, "2026-Q4", -60)
        await add_report(world, "2026-Q4", -10, company=2)
        for number, days in ((1, 5), (2, 30)):
            await store(world, number, f"now() - interval '{days} days'", words="of the first")
        # The same id at the same source, but about the other company.
        await store(world, 1, "now() - interval '4 days'", company=2)
        await store(world, 1, "now() - interval '3 days'", version=2, company=2)
        await store(world, 3, "now() - interval '30 days'", company=2)
        assert await titles(world, first) == ["1.1", "2.1"]
        assert await titles(world, second) == ["1.2"]


async def test_the_parts_of_a_filing_are_taken_from_the_front(enter: Enter) -> None:
    async with enter() as world:
        event_id = await add_event(world.client)
        world.items += [item(n, kind="filing", html="x" * 70_000) for n in range(1, 6)]
        assert await world.collected() == 5
        run = (await world.run(event_id)).json()
        assert [d["title"] for d in run["documents"]] == ["Item 1", "Item 2", "Item 3"]
        assert [d["title"] for d in run["left_out"]] == ["Item 4", "Item 5"]


async def test_the_start_of_a_run_is_read_from_the_database(
    enter: Enter, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Wrong(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Self:
            return cls(2001, 1, 1, tzinfo=tz)

    async with enter() as world:
        event_id = await add_event(world.client)
        await store(world, 1, "now()")
        monkeypatch.setattr("stockme.api.starting.datetime", Wrong)
        run = (await world.run(event_id)).json()
        assert datetime.fromisoformat(run["started_at"]) > NOW


async def test_what_does_not_fit_is_left_out_and_named(enter: Enter) -> None:
    async with enter() as world:
        event_id = await add_event(world.client)
        await store(world, 1, "now() - interval '1 day'", words="ü" * 25_000)
        await store(world, 2, "now() - interval '2 days'", words="x" * 20_000)
        await store(world, 3, "now() - interval '3 days'", words="x" * 5_000)
        run = (await world.run(event_id)).json()
        assert [d["title"] for d in run["documents"]] == ["1.1", "3.1"]
        assert [d["title"] for d in run["left_out"]] == ["2.1"]
        # The run still writes to its row, and must not meet the ALTER TABLE below.
        await asyncio.wait_for(world.app.state.runner.wait(run["id"]), 20)
        change = "UPDATE runs SET left_out = NULL"
        with pytest.raises(DBAPIError, match="Only the status"):
            async with world.app.state.sessions.begin() as session:
                await session.execute(text(change))
        async with world.app.state.sessions.begin() as session:
            for step in ("DISABLE TRIGGER USER", change, "ENABLE TRIGGER USER"):
                await session.execute(text(step if step == change else f"ALTER TABLE runs {step}"))
        old = (await world.client.get(f"/api/runs/{run['id']}")).json()
        assert old["left_out"] is None  # A run from before this was kept does not claim "none".

        # A flood of news leaves the filings their own room.
        world.items.append(item(kind="filing", days_ago=4, html="x" * 200_000))
        await world.collected()
        run = (await world.run(event_id)).json()
        assert [d["title"] for d in run["documents"]] == ["1.1", "3.1", "Item 1"]


async def test_news_with_the_company_in_the_title_come_first(enter: Enter) -> None:
    async with enter() as world:
        event_id = await add_event(world.client)
        async with world.app.state.sessions.begin() as session:
            await session.execute(text("UPDATE companies SET name = 'adidas AG'"))
        # None of them is short enough for the part that is for the newest.
        titles = (
            "Shoes sell well",
            "Adidas cuts its outlook",
            "Adidasette opens",
            "Is adidas dear?",
        )
        world.items += [
            item(n, title=title, days_ago=n, html="x" * 25_000) for n, title in enumerate(titles, 1)
        ]
        assert await world.collected() == 4
        run = (await world.run(event_id)).json()
        # Shown from new to old, as ever.
        assert [d["title"] for d in run["documents"]] == [
            "Adidas cuts its outlook",
            "Is adidas dear?",
        ]
        assert [d["title"] for d in run["left_out"]] == ["Shoes sell well", "Adidasette opens"]


async def test_the_newest_news_stay_whatever_their_title_is(enter: Enter) -> None:
    async with enter() as world:
        event_id = await add_event(world.client)
        async with world.app.state.sessions.begin() as session:
            await session.execute(text("UPDATE companies SET name = 'adidas AG'"))
        world.items += [
            item(1, title="Factories close", days_ago=1, html="x" * 9_000),
            item(2, title="Shoes get dearer", days_ago=2, html="x" * 9_000),
            item(3, title="Shoes sell well", days_ago=3, html="x" * 9_000),
            *(
                item(n, title=f"Adidas, part {n}", days_ago=n, html="x" * 9_000)
                for n in range(4, 14)
            ),
        ]
        assert await world.collected() == 13
        run = (await world.run(event_id)).json()
        # A third for the newest, and the rest for those with the name. Six of 9,000 bytes fit.
        assert [d["title"] for d in run["documents"]] == [
            "Factories close",
            "Shoes get dearer",
            *(f"Adidas, part {n}" for n in range(4, 8)),
        ]


@pytest.mark.parametrize(
    ("company", "title", "named"),
    [
        ("Mercedes-Benz Group", "Mercedes-Benz cuts 2026 outlook", True),
        ("Mercedes-Benz Group", "Mercedes Benz cuts 2026 outlook", True),
        ("Mercedes-Benz Group", "Mercedes\u2011Benz cuts 2026 outlook", True),
        ("Coca Cola", "Coca\u2013Cola grows", True),
        ("Mercedes-Benz Group", "Mercedesbenz", False),
        ("Example's", "Example\u2019s day", True),
        ("Nestl\u00e9", "Nestle\u0301 grows", True),
        ("Nestle\u0301", "Nestl\u00e9 grows", True),
        ("Infineon Technologies AG", "Infineon Technologies' profit rises", True),
        ("Example, Inc.", "Why Example Fell", True),
        ("SAP", "SAP\u2019s cloud grows", True),
        ("SAP", "Trees lose their sap", False),
        ("SAP", "ASAP: ten stocks", False),
        ("Travelers", "Holiday travelers face queues", False),
        ("Deutsche Bank", "Deutsche Telekom grows", False),
        ("A+B (Holding)", "News from A+B (Holding)", True),
    ],
)
def test_a_name_in_a_title(company: str, title: str, named: bool) -> None:
    assert names_company(title, company) == named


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


COPY = """
    INSERT INTO source_documents (company_id, source, source_id, version, kind, title, url, text,
        published_at, fetched_at)
    SELECT company_id, source, source_id, {version}, kind, title, url, 'New', {published}, {fetched}
    FROM source_documents
"""
LONG_AGO = "now() - interval '1 day'"


@pytest.mark.parametrize("replica", [False, True])
@pytest.mark.parametrize(
    ("version", "published", "refusal"),
    [
        (2, LONG_AGO, "edit_date"),
        (2, "now() + interval '1 day'", "edit_date"),
        (3, "NULL", "without a gap"),
        (0, LONG_AGO, "edit_date"),
    ],
)
async def test_an_edit_cannot_be_dated_back_or_skip_a_version(
    enter: Enter, version: int, published: str, refusal: str, replica: bool
) -> None:
    async with enter() as world:
        await add_event(world.client)
        await store(world, 1, "now()")
        copy = COPY.format(version=version, published=published, fetched=LONG_AGO)
        async with world.app.state.sessions() as session:
            if replica:
                await session.execute(text("SET session_replication_role = replica"))
            with pytest.raises(DBAPIError, match=refusal):
                await session.execute(text(copy))


async def test_the_database_sets_the_time_of_the_fetch(enter: Enter) -> None:
    async with enter() as world:
        await add_event(world.client)
        await store(world, 1, LONG_AGO)
        async with world.app.state.sessions.begin() as session:
            copy = COPY.format(version=2, published="NULL", fetched=LONG_AGO)
            await session.execute(text(copy))
        first, edit = await world.rows(
            "SELECT published_at, fetched_at FROM source_documents ORDER BY version"
        )
        assert first.published_at < NOW < first.fetched_at
        assert edit.published_at == edit.fetched_at > first.fetched_at


async def test_items_that_make_no_sense_are_not_stored(enter: Enter) -> None:
    async with enter() as world:
        await add_event(world.client)
        world.items += [
            item(1, at="1970-01-01T00:00:00+00:00"),
            item(2, html="<p> </p>"),
            item(3, url="javascript:alert(1)"),
            item(4, title=" "),
            item(5, title="A\x00B\ud800 " + "x" * 400, html="C\x00D\ud800"),
            item(6, title=None),
            item(7, url=None),
            *(item(8, id=bad) for bad in (None, 8, "", " ", "x" * 201, "a\x00", "a\ud800")),
            item(9, id="x" * 200),
        ]
        assert await world.collected() == 2
        (title, words), _ = await world.rows("SELECT title, text FROM source_documents ORDER BY id")
        assert title.startswith("AB? x")
        assert len(title) == 300
        assert words == "CD?"


async def test_two_collections_at_once_store_everything_once(enter: Enter) -> None:
    async with enter() as world:
        await add_event(world.client)
        world.items += [item(number) for number in range(1, 11)]
        results = await asyncio.gather(*(world.collected() for _ in range(4)))
        assert sum(results) == 10


async def test_a_slower_collection_does_not_put_older_text_on_top(
    enter: Enter, monkeypatch: pytest.MonkeyPatch
) -> None:
    reading = 0

    async def slow_at_first(self: MadeUp, *_: Any) -> AsyncIterator[Document]:
        nonlocal reading
        reading += 1
        words = f"Text {reading}"
        await asyncio.sleep(0.2 if reading == 1 else 0)
        yield Document("a", Kind.NEWS, "Title", "https://x.example", words, NOW)

    monkeypatch.setattr(MadeUp, "fetch", slow_at_first)
    async with enter() as world:
        await add_event(world.client)
        await asyncio.gather(world.collected(), world.collected())
        rows = await world.rows("SELECT text FROM source_documents ORDER BY version")
        assert [row.text for row in rows] == ["Text 1", "Text 2"]


class Second(MadeUp):
    name = "second"


async def test_a_connector_is_told_what_is_stored_and_since_when_it_matters(
    enter: Enter, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: dict[tuple[str, str], tuple[datetime, frozenset[str]]] = {}
    real = MadeUp.fetch

    def listen(
        self: MadeUp, company: Company, since: datetime, known: frozenset[str]
    ) -> AsyncIterator[Document]:
        told[self.name, company.ticker] = since, known
        return real(self, company, since, known)

    monkeypatch.setattr(MadeUp, "fetch", listen)
    async with enter(MadeUp, Second) as world:
        await add_companies(world)
        await store(world, 1, "now()")
        await store(world, 1, "now()", version=2)
        await store(world, 2, "now()")
        await store(world, 3, "now()", company=3)
        await world.collect(1)
        await world.collect(3)
    assert {key: known for key, (_, known) in told.items()} == {
        ("made-up", "EXA"): {"1", "2"},
        ("made-up", "OLD"): {"3"},
        ("second", "EXA"): frozenset(),
        ("second", "OLD"): frozenset(),
    }
    # No report is known for the first; the other reported five days ago.
    assert NOW <= told["made-up", "EXA"][0] + timedelta(days=120) <= datetime.now(UTC)
    assert told["made-up", "OLD"][0] == NOW - timedelta(days=7)


async def test_sources_may_use_the_same_ids(enter: Enter) -> None:
    async with enter(MadeUp, Second) as world:
        await add_companies(world)
        world.items.append(item())
        assert [outcome["new"] for outcome in await world.collect(1)] == [1, 1]
        world.items[0]["html"] = "Edited."
        assert [outcome["new"] for outcome in await world.collect(2)] == [1, 1]
        rows = await world.rows("SELECT version, published_at FROM source_documents")
        assert {(row.version, row.published_at) for row in rows} == {(1, NOW - timedelta(days=1))}


async def test_no_database_connection_is_held_while_a_source_works(
    enter: Enter, monkeypatch: pytest.MonkeyPatch
) -> None:
    held: list[int] = []

    async def count(self: MadeUp, *_: Any) -> AsyncIterator[Document]:
        for number in range(2):
            held.append(world.app.state.sessions.kw["bind"].pool.checkedout())
            yield Document(f"{number}", Kind.NEWS, "Title", "https://x.example", "x", NOW)

    monkeypatch.setattr(MadeUp, "fetch", count)
    async with enter() as world:
        await add_event(world.client)
        assert await world.collected() == 2
    assert held == [0, 0]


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
                "problem": "This source is not connected yet",
                "daily": False,
                "countries": ["DE", "US"],
                "allowance": None,
            },
            {
                "name": "only-us",
                "usable": True,
                "problem": None,
                "daily": False,
                "countries": ["US"],
                "allowance": None,
            },
        ]
        await add_event(world.client)
        refused = await world.client.post("/api/companies/1/collect")
        assert refused.status_code == 409
        assert refused.json()["detail"] == "No connected source covers companies from DE"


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


async def test_the_daily_collection_covers_what_a_source_asks_for(enter: Enter) -> None:
    asked: dict[str, list[str]] = {"only-us": [], "finds-events": []}

    class DailyUS(OnlyUS):
        daily = True

        async def collect(self, company: Company, sessions: SessionFactory) -> int:
            asked[self.name].append(company.ticker)
            return 0

    class FindsEvents(DailyUS):
        name = "finds-events"
        without_event = True

    async with enter(DailyUS, FindsEvents) as world:
        await add_companies(world)
        world.app.state.collector.start_daily()
        await until(lambda: len(asked["finds-events"]) == 3 and len(asked["only-us"]) == 1)
        await asyncio.sleep(0.05)
    assert asked == {"only-us": ["US1"], "finds-events": ["US1", "OLD", "NEW"]}


async def test_a_slow_source_does_not_hold_up_the_others(enter: Enter) -> None:
    class Stuck(Broken):
        daily = True

        async def collect(self, company: Company, sessions: SessionFactory) -> int:
            await asyncio.sleep(60)
            return 0

    async with enter(Stuck, MadeUp) as world:
        await add_companies(world)
        world.status = 403
        world.app.state.collector.check_every = 0.02
        world.app.state.collector.start_daily()
        await until(lambda: asked_for(world).count("EXA") >= 3)


async def test_work_past_midnight_counts_for_the_day_it_began(
    enter: Enter, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def until_tomorrow(*_: Any) -> int:
        monkeypatch.setattr(collector, "TODAY", cast(literal("2099-01-02"), Date))
        return 0

    monkeypatch.setattr(collector, "TODAY", cast(literal("2099-01-01"), Date))
    monkeypatch.setattr(MadeUp, "collect", until_tomorrow)
    async with enter() as world:
        await add_event(world.client)
        await world.collected()
        assert [row.day for row in await world.rows("SELECT day FROM collected_days")] == [
            date(2099, 1, 1)
        ]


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
    assert not [t for t in asyncio.all_tasks() if t.get_name().startswith("daily")]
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


async def test_the_connections_to_sources_are_closed_at_the_end(settings: Settings) -> None:
    class Closing(httpx.MockTransport):
        closed = False

        async def aclose(self) -> None:
            self.closed = True

    transport = Closing(lambda _: httpx.Response(200))
    app = create_app(settings, {}, Http(transport))
    async with app.router.lifespan_context(app):
        assert not transport.closed
    assert transport.closed
