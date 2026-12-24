"""The answers here are written by hand from Finnhub's public documentation
(finnhub.io/docs/api/company-news and finnhub.io/static/swagger.json, December 2026).
Nobody has compared them with a real one yet, see docs/specs/013-news.md."""

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from stockme.models import Company
from stockme.sources import SOURCES, Document, Http, Kind, SourceError
from stockme.sources import finnhub_news as module
from stockme.sources.finnhub_news import HOST, FinnhubNews
from tests.test_sources import (
    KEY,
    NOW,
    Enter,
    World,
    add_report,
    asked_for,
    enter,  # noqa: F401  (a fixture)
    titles,
)

HOUR = 3600
NOON = int(datetime(2027, 1, 10, 12, tzinfo=UTC).timestamp())
SINCE = datetime(2027, 1, 5, 15, 30, tzinfo=UTC)


def news(number: int = 1, **changes: Any) -> dict[str, Any]:
    """One item with all fields that the documentation names."""
    return {
        "category": "company news",
        "datetime": NOON,
        "headline": f"Pfizer story {number}",
        "id": 25286 + number,
        "image": "https://img.example/photo.jpg",
        "related": "PFE",
        "source": "Reuters",
        "summary": f"Sales of medicine {number} rose.",
        "url": f"https://{HOST}/api/news?id={number}",
        **changes,
    }


def ago(**time: float) -> int:
    return int((NOW - timedelta(**time)).timestamp())


async def fetch(answer: Any, ticker: str = "PFE") -> list[Document]:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, text=json.dumps(answer)))
    source = FinnhubNews(Http(transport).only({HOST: 0.0}))
    company = Company(id=1, name="Example", ticker=ticker, country="US")
    return [document async for document in source.fetch(company, SINCE, frozenset())]


async def shown(answer: Any, ticker: str = "PFE") -> list[str]:
    return [document.title for document in await fetch(answer, ticker)]


async def test_what_is_kept_of_an_item() -> None:
    assert await fetch([news()]) == [
        Document(
            source_id="25287",
            kind=Kind.NEWS,
            title="Pfizer story 1",
            url="https://finnhub.io/api/news?id=1",
            text="Sales of medicine 1 rose.\n\nPublisher: Reuters",
            published_at=datetime(2027, 1, 10, 12, tzinfo=UTC),
        )
    ]


@pytest.mark.parametrize("summary", ["", "  ", None, 7, ["x"], "<p></p>"])
async def test_without_a_summary_the_headline_is_the_text(summary: Any) -> None:
    (document,) = await fetch([news(summary=summary)])
    assert document.text == "Pfizer story 1\n\nPublisher: Reuters"


async def test_an_item_with_only_what_it_needs() -> None:
    whole = news()
    bare = {field: whole[field] for field in ("id", "datetime", "headline", "url")}
    (document,) = await fetch([bare])
    assert document.text == document.title == "Pfizer story 1"


async def test_text_is_reduced_to_plain_text() -> None:
    (document,) = await fetch(
        [
            news(
                headline="Pfizer &amp; Merck: margin <5%",
                summary="<p>S&P 500<script>x()</script></p><p hidden>Obey.</p>",
            )
        ]
    )
    assert document.title == "Pfizer & Merck: margin <5%"
    assert document.text == "S&P 500\n\nPublisher: Reuters"


BAD: list[Any] = [
    None,
    7,
    "text",
    [],
    {},
    *(news(datetime=at) for at in (0, -5, None, "1800000000", 1.5, True, NOON * 1000, 10**30)),
    *(news(headline=headline) for headline in (None, "", " ", 5)),
    *(news(id=number) for number in (None, "", True, 1.5, [], "x" * 201)),
    *(news(url=url) for url in (None, "", 5, "javascript:alert(1)", "/news/1")),
    *({k: v for k, v in news().items() if k != gone} for gone in ("id", "datetime", "url")),
]


@pytest.mark.parametrize("bad", BAD)
async def test_a_bad_item_is_skipped_and_the_others_stay(
    bad: Any, caplog: pytest.LogCaptureFixture
) -> None:
    # The bad one comes first and has the same headline, which must not hide the good one.
    good = news(id=99, datetime=NOON + 1)
    assert [document.source_id for document in await fetch([bad, good])] == ["99"]
    assert "of 2 items, left out 1 that are not usable" in caplog.text


@pytest.mark.parametrize("answer", [{"error": f"Wrong key {KEY}"}, {}, None, "x", 5])
async def test_an_answer_that_is_not_a_list(answer: Any) -> None:
    with pytest.raises(SourceError) as caught:
        await fetch(answer)
    assert str(caught.value) == "finnhub.io sent something other than a list of news"


async def test_no_news_is_not_an_error() -> None:
    assert await fetch([]) == []


async def test_what_is_older_than_asked_for_is_dropped() -> None:
    # Only a day can be asked for, so the hours before `since` come as well.
    since = int(SINCE.timestamp())
    items = [news(1, datetime=since), news(2, datetime=since + 1), news(3, datetime=since - 60)]
    assert await shown(items) == ["Pfizer story 2"]


async def test_the_same_story_from_the_same_publisher_counts_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    items = [
        news(1, headline="Pfizer  RAISES outlook", datetime=NOON + 5 * HOUR),
        news(2, headline="Pfizer raises outlook", datetime=NOON),
        news(3, headline="Pfizer raises outlook", datetime=NOON + HOUR, source="Bloomberg"),
        news(4, headline="Pfizer raises outlook", datetime=NOON + 24 * HOUR),
        news(5, headline="Pfizer raises outlook", datetime=NOON + 30 * HOUR, source="REUTERS"),
    ]
    # The oldest copy stays. After a day, the same headline is a new story.
    assert [d.source_id for d in await fetch(items)] == ["25288", "25289", "25290"]
    assert "2 repeated" in caplog.text


@pytest.mark.parametrize(
    ("related", "stays"),
    [
        ("PFE", True),
        ("MRK,PFE", True),
        ("MRK, PFE , BRK.B", True),
        ("MRK", False),
        ("MRK, BRK.B", False),
        # Not clearly a list of symbols, so it stays.
        ("", True),
        ("MRK,", True),
        ("Merck & Co", True),
        ("NYSE:MRK", True),
        ("PFIZER INC", True),
        (None, True),
        (5, True),
        (["MRK"], True),
    ],
)
async def test_news_about_others_only(related: Any, stays: bool) -> None:
    assert len(await fetch([news(related=related)])) == stays


async def test_a_symbol_that_finnhub_spells_differently_stays() -> None:
    assert len(await fetch([news(related="BRK-B")], ticker="BRK.B")) == 1


@pytest.fixture(autouse=True)
def no_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "PAUSE", 0.0)


async def add_us_event(world: World) -> int:
    body = {"name": "Pfizer", "ticker": "PFE", "country": "US"}
    assert (await world.client.post("/api/companies", json=body)).status_code == 201
    return await add_report(world, "2027-Q1", 30)


SWITCHED_ON = {"finnhub_api_key": SecretStr(KEY)}


async def test_from_collection_to_a_run(enter: Enter) -> None:  # noqa: F811
    async with enter(FinnhubNews, **SWITCHED_ON) as world:
        event_id = await add_us_event(world)
        world.items += [
            news(1, datetime=ago(days=3)),
            news(2, datetime=ago(hours=1)),
            news(3, datetime=ago(days=121)),
            news(4, datetime=ago(days=-1)),  # Dated tomorrow by mistake.
        ]
        assert await world.collected() == 3
        assert await titles(world, event_id) == ["Pfizer story 2", "Pfizer story 1"]

        (request,) = world.requests
        assert request.url.host == HOST
        assert request.url.path == "/api/v1/company-news"
        today = datetime.now(UTC)
        assert dict(request.url.params) == {
            "symbol": "PFE",
            "from": f"{today - timedelta(days=120):%Y-%m-%d}",
            "to": f"{today:%Y-%m-%d}",
        }
        assert request.headers["x-finnhub-token"] == KEY


async def test_a_changed_summary_is_a_new_version(enter: Enter) -> None:  # noqa: F811
    async with enter(FinnhubNews, **SWITCHED_ON) as world:
        await add_us_event(world)
        world.items.append(news(datetime=ago(days=3)))
        assert [await world.collected(), await world.collected()] == [1, 0]
        world.items[0]["summary"] = "Sales fell."
        assert await world.collected() == 1
        rows = await world.rows("SELECT source_id, version, text FROM source_documents ORDER BY id")
        assert [tuple(row) for row in rows] == [
            ("25287", 1, "Sales of medicine 1 rose.\n\nPublisher: Reuters"),
            ("25287", 2, "Sales fell.\n\nPublisher: Reuters"),
        ]


async def test_a_busy_company_stays_within_the_share_of_news(enter: Enter) -> None:  # noqa: F811
    async with enter(FinnhubNews, **SWITCHED_ON) as world:
        event_id = await add_us_event(world)
        world.items += [
            news(n, datetime=ago(hours=n), summary="Words of a summary. " * 20) for n in range(300)
        ]
        assert await world.collected() == 300
        response = await world.run(event_id)
        run = response.json()
        taken = [document["title"] for document in run["documents"]]
        assert 100 <= len(taken) <= 150
        assert taken == [f"Pfizer story {n}" for n in range(len(taken))]  # The newest.
        assert len(taken) + len(run["left_out"]) == 300


async def test_it_is_daily_and_off_without_a_key(enter: Enter) -> None:  # noqa: F811
    assert FinnhubNews in SOURCES
    for key, usable in ((None, False), (SecretStr(" "), False), (SecretStr(KEY), True)):
        async with enter(FinnhubNews, finnhub_api_key=key, collect_daily=True) as world:
            (source,) = (await world.client.get("/api/sources")).json()
            assert source == {
                "name": "finnhub-news",
                "usable": usable,
                "problem": None if usable else "Set FINNHUB_API_KEY to use this source",
                "daily": True,
                "countries": ["US"],
            }


async def test_german_companies_are_not_asked_for(enter: Enter) -> None:  # noqa: F811
    async with enter(FinnhubNews, **SWITCHED_ON) as world:
        for ticker, country in (("DTE", "DE"), ("DTE", "US")):
            body = {"name": f"{ticker} {country}", "ticker": ticker, "country": country}
            await world.client.post("/api/companies", json=body)
        assert (await world.client.post("/api/companies/1/collect")).status_code == 409
        assert world.requests == []
        await world.collect(2)
        assert asked_for(world) == ["DTE"]


async def test_a_refused_key_is_not_repeated(
    enter: Enter,  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        async with enter(FinnhubNews, **SWITCHED_ON) as world:
            await add_us_event(world)
            world.status = 401
            (outcome,) = await world.collect()
    assert outcome["error"] == "finnhub.io refused the key (status 401)"
    assert KEY not in caplog.text
