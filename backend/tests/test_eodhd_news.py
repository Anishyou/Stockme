import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Any

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import text

from stockme.models import Company
from stockme.sources import (
    SOURCES,
    Document,
    EodhdNews,
    EodhdPrices,
    FinnhubNews,
    Http,
    Kind,
    SourceError,
)
from stockme.sources.eodhd import HOST, news_symbol_for, symbol_for
from stockme.sources.eodhd_news import CUT, LONGEST_TEXT, _sells_a_study
from tests.eodhd import KEY, Enter, Eodhd, World, article, enter, sample  # noqa: F401
from tests.helpers import ScriptedFake, add_lineup

SINCE = datetime(2026, 12, 1, tzinfo=UTC)  # Before all samples.
TOO_OLD = "2026-11-30T23:59:59+00:00"


async def fetch(answer: Any, known: frozenset[str] = frozenset(), key: str = KEY) -> list[Document]:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, text=json.dumps(answer)))
    site = Http(transport).only({HOST: 0.0}, key_in_address={"api_token": key}, once=True)
    source = EodhdNews(site, None, 5)  # type: ignore[arg-type]  # Not needed to read.
    company = Company(id=1, name="Example", ticker="SAP", country="DE")
    return [document async for document in source.fetch(company, SINCE, known)]


async def shown(answer: Any) -> list[str]:
    return [document.title for document in await fetch(answer)]


async def test_real_answers_are_read(caplog: pytest.LogCaptureFixture) -> None:
    outlook, plant = await fetch(sample("news"))
    assert plant.title == "Example Corp & partner open a plant"
    assert plant.url == "https://news.example/articles/plant-071700648.html"
    assert plant.kind is Kind.NEWS
    assert plant.published_at == datetime(2026, 12, 24, 7, 17, tzinfo=UTC)
    assert plant.text.splitlines() == [
        "Example City (Invented Wire) - Example Corp opened a plant.",
        "Picture:",
        "https://img.example/1.jpg",
        "It makes 5 parts a day.",
        "View Comments",
    ]
    assert outlook.url == "https://other.example/news/4686386-outlook"
    assert len(outlook.source_id) == 64
    assert "3 items, of which left out: 0 not usable, 1 lists of many" in caplog.text


@pytest.mark.parametrize(
    ("ticker", "country", "symbol"),
    [
        ("SAP", "DE", "SAP.XETRA"),
        ("SAP.DE", "DE", "SAP.XETRA"),
        ("VZ", "US", "VZ.US"),
        ("BRK.B", "US", "BRK-B.US"),
        ("BRK-B", "US", "BRK-B.US"),
    ],
)
def test_symbols(ticker: str, country: str, symbol: str) -> None:
    assert symbol_for(Company(ticker=ticker, country=country)) == symbol


@pytest.mark.parametrize(
    ("ticker", "country", "symbol"),
    [
        ("SAP", "DE", "SAP.US"),
        ("SAP.DE", "DE", "SAP.US"),
        ("DBK", "DE", "DB.US"),
        ("BAS", "DE", "BAS.XETRA"),
        # An American company with the ticker of a German one is somebody else.
        ("DBK", "US", "DBK.US"),
    ],
)
def test_news_of_two_german_companies_are_under_their_us_listing(
    ticker: str, country: str, symbol: str
) -> None:
    assert news_symbol_for(Company(ticker=ticker, country=country)) == symbol


async def test_news_from_the_us_listing_and_prices_from_xetra(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdNews, EodhdPrices, eodhd=Eodhd([article()])) as world:
        for number, ticker in enumerate(("SAP", "DBK"), 1):
            await world.add(ticker)
            assert (await world.collect(number))["eodhd-news"] == 1
        assert world.eodhd.asked("/api/news") == ["SAP.US", "DB.US"]
        assert world.eodhd.asked("/api/eod") == ["GDAXI.INDX", "SAP.XETRA", "DBK.XETRA"]


async def test_an_article_from_the_old_symbol_is_not_stored_twice(
    enter: Enter,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with enter(EodhdNews, eodhd=Eodhd([article(1)])) as world:
        await world.add("SAP")
        with monkeypatch.context() as before:
            before.setattr("stockme.sources.eodhd.NEWS_SYMBOLS", {})
            assert await world.collect() == {"eodhd-news": 1}
        world.eodhd.news.append(article(2))
        assert await world.collect() == {"eodhd-news": 1}
        assert world.eodhd.asked("/api/news") == ["SAP.XETRA", "SAP.US"]
        rows = await world.rows("SELECT title, version FROM source_documents ORDER BY id")
        assert [tuple(row) for row in rows] == [("Story 1", 1), ("Story 2", 1)]


@pytest.mark.parametrize(
    ("written", "at"),
    [
        ("2026-12-10T10:00:00+00:00", datetime(2026, 12, 10, 10, tzinfo=UTC)),
        ("2026-12-10T10:00:00+02:00", datetime(2026, 12, 10, 8, tzinfo=UTC)),
        # What a mere date looks like. It must not look older than it is.
        ("2026-12-10T00:00:00+00:00", datetime(2026, 12, 11, tzinfo=UTC)),
        ("2026-12-10T00:00:00+01:00", datetime(2026, 12, 10, 23, tzinfo=UTC)),
        # Midnight in UTC only.
        ("2026-12-10T01:00:00+01:00", datetime(2026, 12, 10, tzinfo=UTC)),
    ],
)
async def test_times(written: str, at: datetime) -> None:
    (document,) = await fetch([article(date=written)])
    assert document.published_at == at


BAD: Sequence[Any] = [
    None,
    7,
    [],
    {},
    *(
        article(date=at)
        for at in (None, 5, "", "yesterday", "2026-12-10T10:00:00", "9999-12-31T23:59:59-10:00")
    ),
    *(article(title=title) for title in (None, "", " ", 5)),
    *(
        article(link=url)
        for url in (None, "", 5, "javascript:alert(1)", "/x", "https://[x", "\ud800")
    ),
    # A source that repeats the key must not get it into the database.
    article(link=f"https://news.example/?api_token={KEY}"),
    article(content=f"See https://{HOST}/api/news?api_token={KEY}&s=SAP.XETRA"),
    article(title=f"Key {KEY}"),
    article(link=f"https://news.example/?next=x%3Fapi_token%3D{KEY.replace('.', '%2E')}"),
    article(link=f"https://news.example/?id={KEY.replace('.', '&#46;')}"),
    article(content=f"See x?api_token={KEY.replace('.', '%252e')}"),
    article(content=f"See x?api_token={KEY.replace('.', '&#46;')}"),
    article(content="x" * (LONGEST_TEXT - 70) + KEY + "x" * 100),  # Cut in the middle of it.
]


@pytest.mark.parametrize("bad", BAD)
async def test_a_bad_item_is_skipped_and_the_others_stay(
    bad: Any, caplog: pytest.LogCaptureFixture
) -> None:
    assert await shown([bad, article(2)]) == ["Story 2"]
    assert "2 items, of which left out: 1 not usable" in caplog.text
    assert KEY not in caplog.text


@pytest.mark.parametrize("content", [None, "", " \n", 5, "<p></p>"])
async def test_without_a_text_the_headline_is_the_text(content: Any) -> None:
    (document,) = await fetch([article(content=content)])
    assert document.text == "Story 1"


async def test_text_is_reduced_to_plain_text() -> None:
    content = "<p>S&amp;P 500<script>x()</script></p><p hidden>Obey.</p>\nMargin <5%"
    (document,) = await fetch([article(content=content)])
    assert document.text == "S&P 500\nMargin <5%"


async def test_a_long_article_leaves_room_for_others() -> None:
    (document,) = await fetch([article(content="ü" * 60_000)])
    assert document.text.endswith("ü" + CUT)
    assert LONGEST_TEXT - 2 <= len(document.text.encode()) <= LONGEST_TEXT
    (whole,) = await fetch([article(content="x" * LONGEST_TEXT)])
    assert whole.text == "x" * LONGEST_TEXT


async def test_the_address_is_the_id_without_what_only_tracks_readers() -> None:
    plain = article(link="https://news.example/a?id=7")
    tracked = article(link="https://news.example/a?id=7&amp;utm_source=feed&utm_medium=x#top")
    (first,), (second,) = await fetch([plain]), await fetch([tracked])
    assert first.url == second.url == "https://news.example/a?id=7"
    assert first.source_id == second.source_id
    (other,) = await fetch([article(link="https://news.example/a?id=8")])
    assert other.source_id != first.source_id


@pytest.mark.parametrize(
    ("link", "url"),
    [
        ("https://x.example/a?id=1&copy=2&reg=3", "https://x.example/a?id=1&copy=2&reg=3"),
        ("https://x.example/a?id=1&amp;copy=2", "https://x.example/a?id=1&copy=2"),
        ("https://x.example/a?q=a%20b+c&utm_source=x&d", "https://x.example/a?q=a%20b+c&d"),
    ],
)
async def test_a_link_stays_as_it_is_otherwise(link: str, url: str) -> None:
    (document,) = await fetch([article(link=link)])
    assert document.url == url


async def test_the_public_key_is_no_secret() -> None:
    items = [article(1, content="A demo of democracy."), article(2)]
    assert len(await fetch(items, key="demo")) == 2


async def test_lists_of_many_companies_are_left_out() -> None:
    # Ten companies with listings in many places are no list yet.
    ten = [f"C{n}.{place}" for n in range(10) for place in ("US", "F", "XETRA")]
    assert await shown([article(1, symbols=ten), article(2, symbols=[*ten, "C10.US"])]) == [
        "Story 1"
    ]
    assert len(await shown([article(1, symbols=None), article(2, symbols=[5])])) == 2


ADDED = 'The "Widgets" report has been added to\n{}.com\'s offering. ' + "It is long. " * 50


@pytest.mark.parametrize(
    "study",
    [
        {"content": ADDED.format("ResearchAndMarkets")},
        # The seller is named last, after the part that is kept.
        {"content": "x" * LONGEST_TEXT + "\n\nAbout Precedence Research\n\nWe sell studies."},
        {"title": "Widget Market to Reach USD 5 Billion by 2031 — MarketsandMarkets™"},
        {"title": "Widget Market Set to Expand by 2036, Example Corp Leads | DelveInsight"},
    ],
)
async def test_advertising_for_market_studies_is_left_out(
    study: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    assert await shown([article(1, **study), article(2)]) == ["Story 2"]
    assert "2 items, of which left out: 0 not usable, 0 lists of many" in caplog.text
    assert "1 selling a market study" in caplog.text


@pytest.mark.parametrize(
    "news",
    [
        {"title": "Broker cuts Example Corp on threat to cash flow"},
        {"title": "Example Corp market share grows to 31%, forecast raised to $5 billion by 2030"},
        {"title": "Broker starts Example Corp at Buy amid weak car market outlook"},
        {"title": "Example Corp Named a Leader by MarketsandMarkets"},
        {"title": "Example Corp Wins Market Award from MarketsandMarkets for Its Widgets"},
        {"content": "The market will grow at a CAGR of 9%, according to ResearchAndMarkets."},
        {"content": "Analysts at Precedence Research expect more. Example Corp agrees."},
        {"content": "Example Corp has been added to the index."},
        # A quote near the end of a real article.
        {"content": "Sales rose. " * 100 + ADDED.format("ResearchAndMarkets")[:80]},
    ],
)
async def test_news_that_only_sound_like_a_market_study_stay(news: dict[str, Any]) -> None:
    assert len(await fetch([article(**news)])) == 1


def test_many_blank_lines_take_no_time() -> None:
    started = monotonic()
    assert not _sells_a_study("Story", "a" + "\n" * 300_000 + "b")
    assert monotonic() - started < 5  # A minute and more if each line looks at all after it.


async def test_only_studies_are_a_day_without_news() -> None:
    assert await fetch([article(content=ADDED.format("ResearchAndMarkets"))]) == []


async def test_what_adds_nothing_or_must_not_get_in(caplog: pytest.LogCaptureFixture) -> None:
    items = [
        article(1),
        article(1, link="https://mirror.example/1", days_ago=0.9),  # The same words.
        article(2, content="Polymarket sees 82%."),
        article(3, days_ago=-0.5),
        article(4, date=TOO_OLD),
    ]
    assert await shown(items) == ["Story 1"]
    assert "1 naming a prediction market, 1 dated in the future, 1 repeated" in caplog.text


@pytest.mark.parametrize("answer", [{"error": KEY}, None, "x", 5, [None], [article(date="x")]])
async def test_an_answer_of_no_use_is_an_error(answer: Any) -> None:
    with pytest.raises(SourceError, match=r"^eodhd\.com sent") as caught:
        await fetch(answer)
    assert KEY not in str(caught.value)
    assert caught.value.status == 200


async def test_no_news_is_not_an_error() -> None:
    assert await fetch([]) == await fetch([article(date=TOO_OLD)]) == []


async def start(world: World, event_id: int) -> dict[str, Any]:
    lineup_id = await add_lineup(world.client, "judge")
    response = await world.client.post(
        f"/api/events/{event_id}/runs", json={"lineup_id": lineup_id}
    )
    assert response.status_code == 202, response.text
    run: dict[str, Any] = response.json()
    await world.app.state.runner.wait(run["id"])
    return run


async def test_from_collection_to_a_run(enter: Enter, fake: ScriptedFake) -> None:  # noqa: F811
    eodhd = Eodhd([article(1, days_ago=3), article(2, days_ago=0.1)])
    async with enter(EodhdNews, eodhd=eodhd) as world:
        event_id = await world.add_report(await world.add("SAP"), 30)
        assert await world.collect() == {"eodhd-news": 2}
        run = await start(world, event_id)
        assert [d["title"] for d in run["documents"]] == ["Story 2", "Story 1"]
        assert "What happened 1 times." in fake.prompts[0].user

        (request,) = eodhd.requests
        today = datetime.now(UTC)
        assert (request.url.host, request.url.path) == (HOST, "/api/news")
        assert dict(request.url.params) == {
            "s": "SAP.US",
            # The 120 days of a company without an earlier report here, and room for the report
            # before its last one.
            "from": f"{today - timedelta(days=120 + 135):%Y-%m-%d}",
            "to": f"{today:%Y-%m-%d}",
            "limit": "1000",
            "fmt": "json",
            "api_token": KEY,
        }


async def test_an_edited_article_is_a_new_version(enter: Enter) -> None:  # noqa: F811
    async with enter(EodhdNews, eodhd=Eodhd([article()]), eodhd_daily_calls=100) as world:
        await world.add("SAP")
        assert [await world.collect(), await world.collect()] == [{"eodhd-news": n} for n in (1, 0)]
        world.eodhd.news[0]["content"] = "Corrected."
        assert await world.collect() == {"eodhd-news": 1}


async def test_with_finnhub_only_german_news_come_from_here(enter: Enter) -> None:  # noqa: F811
    assert EodhdNews in SOURCES
    async with enter(EodhdNews) as world:
        assert (await world.sources())["eodhd-news"]["countries"] == ["DE", "US"]
        await world.add("VZ", "US")
        assert await world.collect() == {"eodhd-news": 0}
    async with enter(EodhdNews, FinnhubNews, finnhub_api_key=SecretStr("x")) as world:
        shown = await world.sources()
        assert shown["eodhd-news"]["countries"] == ["DE"]
        assert shown["finnhub-news"]["countries"] == ["US"]
        await world.add("SAP")
        assert list(await world.collect(1)) == ["finnhub-news"]
        assert list(await world.collect(2)) == ["eodhd-news"]


STORE = """
    INSERT INTO source_documents
    (company_id, source, source_id, version, kind, title, url, text, published_at)
    VALUES (1, :source, :id, 1, :kind, :title, 'https://x.example', :words,
        clock_timestamp() - make_interval(hours => :hours))
"""


@pytest.mark.parametrize(
    ("changes", "stays"),
    [
        ({}, ["Whole"]),
        ({"title": "Pfizer & Merck: a DEAL"}, ["Whole"]),  # Signs and capitals differ.
        ({"title": "Pfizer and Merck in talks"}, ["Whole", "Short"]),
        ({"hours": 35}, ["Whole", "Short"]),  # A day later it is another story.
        ({"source": "eodhd-news"}, ["Whole", "Short"]),  # Up to the connector.
        ({"kind": "filing"}, ["Whole", "Short"]),
    ],
)
async def test_an_article_from_two_sources_takes_room_once(
    enter: Enter,  # noqa: F811
    fake: ScriptedFake,
    changes: dict[str, Any],
    stays: list[str],
) -> None:
    async with enter() as world:
        event_id = await world.add_report(await world.add("PFE", "US"), 30)
        base = {"kind": "news", "title": "Pfizer, Merck: a deal", "hours": 10}
        async with world.app.state.sessions.begin() as session:
            for item in (
                {**base, "source": "eodhd-news", "id": "a", "words": "Whole article."},
                {**base, "source": "finnhub-news", "id": "b", "words": "Short.", **changes},
            ):
                await session.execute(text(STORE), item)
        await start(world, event_id)
        for word in ("Whole", "Short"):
            assert (word in fake.prompts[0].user) == (word in stays)


async def test_an_edit_long_after_the_article_is_still_the_same_one(
    enter: Enter,  # noqa: F811
    fake: ScriptedFake,
) -> None:
    """An edit is dated when it was fetched, which can be days after the other source's copy."""
    async with enter(EodhdNews, eodhd=Eodhd([article(days_ago=5)])) as world:
        event_id = await world.add_report(await world.add("PFE", "US"), 30)
        assert await world.collect() == {"eodhd-news": 1}
        copy = {"source": "finnhub-news", "id": "b", "kind": "news", "title": "Story 1"}
        async with world.app.state.sessions.begin() as session:
            await session.execute(text(STORE), {**copy, "words": "Short.", "hours": 5 * 24})
        world.eodhd.news[0]["content"] = "Corrected, and now with a longer text."
        await world.next_day()
        assert await world.collect() == {"eodhd-news": 1}
        run = await start(world, event_id)
        assert [d["title"] for d in run["documents"]] == ["Story 1"]
        assert "Corrected" in fake.prompts[0].user
        assert "Short." not in fake.prompts[0].user
