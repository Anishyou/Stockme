"""The answers here are written by hand from Finnhub's public documentation
(finnhub.io/docs/api/company-news and finnhub.io/static/swagger.json, December 2026).
Nobody has compared them with a real one yet, see docs/specs/013-news.md."""

import json
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from stockme.config import Settings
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
DAY = 24 * HOUR
NOON = int(datetime(2026, 11, 10, 12, tzinfo=UTC).timestamp())
SINCE = datetime(2026, 11, 5, 15, 30, tzinfo=UTC)
PAUSE = module.PAUSE  # The real one, which most tests here do without.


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


def ago(**span: float) -> int:
    return int((NOW - timedelta(**span)).timestamp())


async def fetch(
    answer: Any, ticker: str = "PFE", known: frozenset[str] = frozenset()
) -> list[Document]:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, text=json.dumps(answer)))
    source = FinnhubNews(Http(transport).only({HOST: 0.0}))
    company = Company(id=1, name="Example", ticker=ticker, country="US")
    return [document async for document in source.fetch(company, SINCE, known)]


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
            published_at=datetime(2026, 11, 10, 12, tzinfo=UTC),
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
    # The bad one comes first with the same words, which must not hide the good one.
    good = news(id=99, datetime=NOON + 1)
    assert [document.source_id for document in await fetch([bad, good])] == ["99"]
    assert "2 items, of which left out: 1 not usable" in caplog.text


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


async def ids(answer: Any, *known: str) -> list[str]:
    return [document.source_id for document in await fetch(answer, known=frozenset(known))]


def copy(number: int, **changes: Any) -> dict[str, Any]:
    """The same words as every other copy."""
    return news(1, **{"id": number, **changes})


async def test_a_true_copy_counts_once(caplog: pytest.LogCaptureFixture) -> None:
    items = [
        copy(1, datetime=NOON + 5),
        copy(2),  # The oldest one stays.
        copy(3, source="Bloomberg"),
        copy(4, summary="Sales of medicine 1 rose, and the outlook as well."),
        copy(5, headline="Pfizer story 1, updated"),
    ]
    assert sorted(await ids(items)) == ["2", "3", "4", "5"]
    assert "1 repeated" in caplog.text


@pytest.mark.parametrize(("later", "stays"), [(DAY - 1, ["1"]), (DAY, ["1", "2"])])
async def test_the_same_words_a_day_later_are_a_new_story(later: int, stays: list[str]) -> None:
    items = [copy(1), copy(2, datetime=NOON + later)]
    assert await ids(items) == await ids(items[::-1]) == stays


@pytest.mark.parametrize("source", [None, "", " ", 5])
async def test_without_a_publisher_nothing_counts_as_a_copy(source: Any) -> None:
    assert await ids([copy(1, source=source), copy(2, source=source)]) == ["1", "2"]


async def test_what_is_stored_is_never_a_copy() -> None:
    # An older copy appears after 2 was stored. Edits of 2 must still arrive.
    items = [copy(1), copy(2, datetime=NOON + HOUR)]
    assert await ids(items, "2") == ["2"]
    assert await ids(items, "1", "2") == ["1", "2"]


async def test_the_same_id_twice_gives_the_same_item_every_time() -> None:
    older, newer = news(summary="First."), news(summary="Another.", datetime=NOON + 1)
    same_time = news(summary="Second.")
    for answer, text in (([older, newer], "Another."), ([older, same_time], "Second.")):
        for items in (answer, answer[::-1]):
            (document,) = await fetch(items)
            assert document.text.startswith(text)


async def test_the_publisher_is_plain_text_and_short() -> None:
    (document,) = await fetch([news(source="<b>AT&amp;T\n\nNews</b> " + "x" * 500)])
    assert document.text == "Sales of medicine 1 rose.\n\nPublisher: AT&T News " + "x" * 90


@pytest.mark.parametrize(
    "changes",
    [
        {"headline": "Polymarket gives an 82% chance that Pfizer beats"},
        {"summary": "Traders on KALSHI's site see 82%."},
        {"source": "PredictIt: 82% yes"},
        {"url": "https://news.example/prediction-market-says-82-percent"},
        {"summary": "", "headline": "x" * 400 + " Polymarket: 82%"},
        {"summary": "Betting  markets see 82%."},
        {"summary": "Poly<b>market</b>: 82%."},
        # Business news, which is the price of the rule.
        {"headline": "JPMorgan weighs clearing for Kalshi"},
        {"summary": "PredictionMarkets see 82%."},
        {"summary": "Prediction\u2011market traders see 82%."},
        {"url": "https://news.example/prediction_market/82"},
        {"url": "https://news.example/betting%20market/82"},
        {"headline": "Prognosemarkt sieht 82 Prozent"},
        {"summary": "Auf Prognosemärkten stehen 82 Prozent."},
        {"summary": "Vorhersage-Märkte sehen 82 Prozent."},
        {"summary": "Der Kurs des Vorhersagemarktes: 82."},
        {"summary": "WETTMÄRKTE erwarten 82 Prozent."},
        {"summary": "Wettma\u0308rkte erwarten 82 Prozent."},
        {"url": "https://news.example/wettmaerkte-sehen-82"},
        {"url": "https://news.example/prognosem%C3%A4rkte"},
    ],
)
async def test_what_names_a_prediction_market_is_left_out(
    changes: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    assert await fetch([news(**changes)]) == []  # And it is no error.
    assert "1 naming a prediction market" in caplog.text


async def test_a_copy_with_odds_does_not_hide_a_clean_one() -> None:
    odds = "https://news.example/polymarket"
    assert await ids([copy(1, url=odds), copy(2, datetime=NOON + 1)]) == ["2"]


async def test_other_german_markets_stay() -> None:
    summary = "Prognose: Markt wächst. Der Wettbewerb im Markt und der Wettermarkt nehmen zu."
    assert await ids([news(summary=summary)])


async def test_other_markets_stay() -> None:
    assert await ids([news(summary="The market for this medicine grows. Prediction: 5%.")])


@pytest.mark.parametrize(
    "answer",
    [
        [news(1, datetime=NOON * 1000), news(2, datetime=NOON * 1000)],
        [news(1, related="MRK"), news(2, related="MRK")],
        [news(1, related="MRK"), None],
    ],
)
async def test_an_answer_without_anything_usable_is_an_error(answer: Any) -> None:
    with pytest.raises(SourceError, match=r"^finnhub\.io sent news, but none"):
        await fetch(answer)


async def test_an_answer_with_nothing_new_is_not_an_error() -> None:
    old = news(1, datetime=NOON - 30 * DAY)
    future = news(2, datetime=ago(days=-1))
    assert await fetch([old]) == await fetch([future]) == await fetch([None, old]) == []


@pytest.mark.parametrize(
    ("related", "stays"),
    [
        ("PFE", True),
        ("MRK,PFE", True),
        ("MRK, PFE , BRK.B", True),
        ("MRK", False),
        ("MRK, BRK.B", False),
        ("BRK-B", False),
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
    assert len(await fetch([news(1), news(2, related=related)])) == 1 + stays


@pytest.mark.parametrize(("ticker", "related"), [("BRK.B", "BRK-B"), ("BRK-B", "MRK, BRK.B")])
async def test_a_symbol_may_be_spelled_with_a_dot_or_a_dash(ticker: str, related: str) -> None:
    assert len(await fetch([news(related=related)], ticker)) == 1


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
        ]
        assert await world.collected() == 2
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


async def test_a_repeated_collection_with_copies_stores_nothing_new(enter: Enter) -> None:  # noqa: F811
    async with enter(FinnhubNews, **SWITCHED_ON) as world:
        await add_us_event(world)
        world.items += [
            copy(1, datetime=ago(hours=9)),
            copy(2, datetime=ago(hours=8)),
            copy(3, summary="First.", datetime=ago(hours=7)),
            copy(3, summary="Second.", datetime=ago(hours=7)),
        ]
        assert [await world.collected(), await world.collected()] == [2, 0]
        world.items.reverse()
        assert await world.collected() == 0

        # An older copy of what is stored adds nothing, and does not hide an edit of it.
        world.items.append(copy(4, datetime=ago(hours=10)))
        assert await world.collected() == 0
        next(item for item in world.items if item["id"] == 1)["summary"] = "Edited."
        # Its copies are none any more, so the oldest of them comes with it, once.
        assert [await world.collected(), await world.collected()] == [2, 0]
        rows = await world.rows(
            "SELECT text FROM source_documents WHERE source_id = '1' ORDER BY id"
        )
        assert [row.text.split("\n")[0] for row in rows] == ["Sales of medicine 1 rose.", "Edited."]


async def test_the_same_words_days_before_a_stored_item_are_no_copy(enter: Enter) -> None:  # noqa: F811
    async with enter(FinnhubNews, **SWITCHED_ON) as world:
        await add_us_event(world)
        world.items.append(copy(1, datetime=ago(hours=9)))
        assert await world.collected() == 1
        world.items.append(copy(2, datetime=ago(days=2, hours=9)))
        assert await world.collected() == 1


async def test_an_item_from_the_future_waits_for_its_time(enter: Enter) -> None:  # noqa: F811
    async with enter(FinnhubNews, **SWITCHED_ON) as world:
        event_id = await add_us_event(world)
        world.items += [news(1, datetime=ago(hours=1)), news(2, datetime=ago(days=-1))]
        assert await world.collected() == 1
        world.items[1]["summary"] = "Edited before its time."
        assert await world.collected() == 0
        assert await titles(world, event_id) == ["Pfizer story 1"]

        world.items[1]["datetime"] = ago(minutes=1)  # Its time has come.
        assert await world.collected() == 1
        assert await titles(world, event_id) == ["Pfizer story 2", "Pfizer story 1"]


async def test_a_stored_item_that_gains_odds_keeps_its_clean_version(enter: Enter) -> None:  # noqa: F811
    async with enter(FinnhubNews, **SWITCHED_ON) as world:
        event_id = await add_us_event(world)
        world.items.append(news(datetime=ago(days=1)))
        assert await world.collected() == 1
        world.items[0]["summary"] = "Kalshi sees an 82% chance."
        assert await world.collected() == 0
        (document,) = (await world.run(event_id)).json()["documents"]
        assert datetime.fromisoformat(document["published_at"]).timestamp() == ago(days=1)
        (row,) = await world.rows("SELECT text FROM source_documents")
        assert row.text.startswith("Sales of medicine 1 rose.")


async def test_times_in_another_unit_do_not_count_as_a_collected_day(enter: Enter) -> None:  # noqa: F811
    async with enter(FinnhubNews, **SWITCHED_ON) as world:
        await add_us_event(world)
        world.items.append(news(datetime=ago(days=1) * 1000))
        (outcome,) = await world.collect()
        assert outcome["error"].startswith("finnhub.io sent news, but none")
        assert await world.rows("SELECT FROM collected_days") == []


async def test_there_is_a_pause_between_two_requests(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "PAUSE", PAUSE)
    times: list[float] = []

    def answer(_: httpx.Request) -> httpx.Response:
        times.append(time.monotonic())
        return httpx.Response(200, text="[]")

    switched_on = settings.model_copy(update=SWITCHED_ON)
    source = FinnhubNews.from_settings(switched_on, Http(httpx.MockTransport(answer)))
    assert source is not None
    company = Company(id=1, name="Pfizer", ticker="PFE", country="US")
    for _ in range(2):
        assert [d async for d in source.fetch(company, SINCE, frozenset())] == []
    assert times[1] - times[0] > 1  # No more than 60 in a minute.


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
                "allowance": None,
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
