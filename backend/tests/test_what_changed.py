"""From two stored reports to findings: who reads which report, what a run does without two of
them, and what it costs. See docs/specs/039-what-changed.md."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import IntegrityError

from stockme.config import Settings
from stockme.main import create_app
from stockme.providers import Prompt
from stockme.sources import Document, EodhdNews, Kind, own_reports
from stockme.sources.documents import SHARES, choose_documents, store
from stockme.sources.eodhd_news import LONGEST_STATEMENT, LONGEST_TEXT
from tests.conftest import migrate, run_on_server
from tests.eodhd import Enter, Eodhd, article, enter  # noqa: F401
from tests.helpers import ScriptedFake, add_event, add_lineup, is_judge
from tests.price_helpers import (
    LAST_DAY,
    FakeCloses,
    add_microsoft,
    ask_price,
    every_day_one_percent,
)
from tests.statements import FIRMER, PROMISE, RISK, SECOND, SOFTER, THIRD, statement
from tests.test_chat import PricedFake, add_report, finish, say, serving, start
from tests.test_migrations import IN_USE

TEAM = ("filings", "news", "numbers", "changes", "bull", "bear", "judge")
NEWEST = statement(FIRMER, RISK)
EARLIER = statement(SOFTER, PROMISE)
ONLY_EARLIER = "share buyback of 200 million"


async def keep(app: FastAPI, title: str, words: str, days_ago: float, **changes: Any) -> None:
    found = Document(
        source_id=title,
        kind=changes.pop("kind", Kind.NEWS),
        title=title,
        url="https://example.com/" + title.replace(" ", "-"),
        text=words,
        published_at=datetime.now(UTC) - timedelta(days=days_ago),
    )
    assert await store(app.state.sessions, 1, "made-up", found)


async def keep_two(app: FastAPI) -> None:
    await keep(app, THIRD, NEWEST, 64)
    await keep(app, SECOND, EARLIER, 155)
    await keep(app, "Pumps are in demand", "Everybody wants pumps.", 3)


async def run(client: AsyncClient, app: FastAPI, *roles: str, **body: Any) -> dict[str, Any]:
    """A finished run about the first event, with the stored documents."""
    lineup_id = await add_lineup(client, *roles)
    started = await client.post("/api/events/1/runs", json={"lineup_id": lineup_id, **body})
    assert started.status_code == 202, started.text
    await app.state.runner.wait(started.json()["id"])
    shown: dict[str, Any] = (await client.get(f"/api/runs/{started.json()['id']}")).json()
    assert shown["status"] == "done", shown["error"]
    # What was left out is still known later.
    assert shown["left_out"] == started.json()["left_out"]
    return shown


def asked(fake: ScriptedFake, start: str) -> list[Prompt]:
    return [prompt for prompt in fake.prompts if prompt.system.startswith(start)]


def of(run: dict[str, Any], role: str) -> dict[str, Any]:
    agent: dict[str, Any] = next(agent for agent in run["agents"] if agent["role"] == role)
    return agent


async def test_from_two_stored_reports_to_findings(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    await add_event(client)
    await keep_two(app)
    # Stored already, but nobody outside could read it yet.
    await keep(app, "Example Reports Fourth Quarter 2026 Results", "From tomorrow. " * 500, -1)
    shown = await run(client, app, *TEAM)

    assert [(d["name"], d["title"], d["report"]) for d in shown["documents"]] == [
        ("D1", "Pumps are in demand", None),
        ("D2", THIRD, "newest"),
        ("D3", SECOND, "earlier"),
    ]
    assert not any("From tomorrow" in prompt.user for prompt in fake.prompts)
    outlook, gone, new = of(shown, "changes")["claims"]
    assert outlook == {
        "text": "Written by the fake provider.",
        "document": "D2",
        "change": {
            "kind": "outlook",
            "direction": "unclear",
            "before": {"text": SOFTER, "document": "D3"},
            "after": {"text": FIRMER, "document": "D2"},
        },
    }
    assert (gone["change"]["before"]["text"], gone["change"]["after"]) == (PROMISE, None)
    assert (new["change"]["before"], new["change"]["after"]["text"]) == (None, RISK)
    assert of(shown, "changes")["reason"] is None

    # Only this one agent reads the earlier report, and the later stages get what it found.
    (compared,) = asked(fake, "You compare two reports")
    assert "The earlier report: D3. The newest report: D2." in compared.system
    assert "Everybody wants pumps" not in compared.user
    for prompt in fake.prompts:
        assert ("Example makes pumps" in prompt.user) == (prompt.schema_name != "verdict") or (
            prompt.schema_name == "claims" and FIRMER in prompt.user
        )
    analysts = [p for p in fake.prompts if "Everybody wants pumps" in p.user]
    assert len(analysts) == 3
    assert not any(ONLY_EARLIER in prompt.user for prompt in analysts)
    later = [p for p in fake.prompts if p not in analysts and p is not compared]
    assert len(later) == 3
    for prompt in later:
        assert SOFTER in prompt.user
        assert FIRMER in prompt.user
        assert ONLY_EARLIER in prompt.user


async def test_invented_quotes_never_reach_the_page_or_the_others(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    def answer(prompt: Prompt, _: int) -> str | None:
        found = {"kind": "outlook", "direction": "worse", "text": "It is less sure.", "old": SOFTER}
        invented = {**found, "text": "It gave up.", "new": "We expect revenue to fall by half."}
        changes = [invented, {**found, "new": FIRMER}]
        return json.dumps({"changes": changes}) if prompt.schema_name == "changes" else None

    fake.answer = answer
    await add_event(client)
    await keep_two(app)
    changes = of(await run(client, app, "changes", "judge"), "changes")
    assert [claim["text"] for claim in changes["claims"]] == ["It is less sure."]
    assert changes["claims_dropped"] == 1
    assert "It is less sure." in fake.prompts[-1].user
    assert "It gave up." not in fake.prompts[-1].user


@pytest.mark.parametrize(
    ("stored", "why"),
    [
        ([], own_reports.NONE_STORED),
        ([(THIRD, 64)], own_reports.ONLY_ONE),
        ([(THIRD, 10), (SECOND, 30)], "20 days apart. That is too close together"),
        # Out of reach for a run, but it is stored, so nobody may say that there is only one.
        ([(THIRD, 10), (SECOND, 210)], "200 days apart. That is too far apart"),
        ([("Example shares climb after Q3 results", 64), (SECOND, 155)], own_reports.NONE_STORED),
    ],
)
async def test_without_two_reports_the_agent_is_not_asked(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake, stored: list[Any], why: str
) -> None:
    fake.highest, fake.cost = Decimal("0.05"), Decimal("0.01")
    await add_event(client)
    await keep(app, "Pumps are in demand", "Everybody wants pumps.", 3)
    for title, days_ago in stored:
        await keep(app, title, NEWEST, days_ago)
    shown = await run(client, app, *TEAM)
    assert asked(fake, "You compare two reports") == []
    assert len(fake.prompts) == len(TEAM) - 1
    changes = of(shown, "changes")
    assert (changes["state"], changes["calls"], changes["claims"]) == ("done", 0, [])
    assert Decimal(changes["cost_usd"]) == 0
    assert why in changes["reason"]
    assert {d["report"] for d in shown["documents"]} == {None}


async def test_a_team_without_the_agent_never_sees_the_earlier_report(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    await add_event(client)
    # Published within the time that an ordinary run reads, so it would be read otherwise.
    await keep(app, THIRD, NEWEST, 10)
    await keep(app, SECOND, EARLIER, 100)
    shown = await run(client, app, "news", "judge")
    assert [(d["title"], d["report"]) for d in shown["documents"]] == [(THIRD, None)]
    # Its reader could miss it, so it is named with the reason.
    assert [(d["title"], d["because"]) for d in shown["left_out"]] == [(SECOND, "earlier_report")]
    assert not any(ONLY_EARLIER in prompt.user for prompt in fake.prompts)
    assert (await run(client, app, *TEAM))["left_out"] == []


async def test_an_older_report_was_never_there_to_be_left_out(
    client: AsyncClient, app: FastAPI
) -> None:
    await add_event(client)
    await keep_two(app)
    assert (await run(client, app, "news", "judge"))["left_out"] == []


def cut(words: str) -> str:
    """As it was stored when long texts were cut sooner."""
    return words[:12_000].rstrip() + own_reports.CUT


async def test_a_statement_that_is_stored_in_full_later_keeps_its_day(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    await add_event(client)
    await keep(app, "Pumps are in demand", "Everybody wants pumps.", 3)
    long_new, long_old = (words + "Notes. " * 3000 + "End." for words in (NEWEST, EARLIER))
    for words_new, words_old in ((cut(long_new), cut(long_old)), (long_new, long_old)):
        await keep(app, THIRD, words_new, 64)
        await keep(app, SECOND, words_old, 155)
    shown = await run(client, app, *TEAM)
    days = {d["title"]: _days_ago(d["published_at"]) for d in shown["documents"]}
    assert days == {"Pumps are in demand": 3, THIRD: 64, SECOND: 155}
    (compared,) = asked(fake, "You compare two reports")
    assert compared.user.count("End.") == 2
    assert own_reports.CUT not in compared.user
    assert len(of(shown, "changes")["claims"]) == 3

    # The old one is not news for those who read no earlier report, although it was stored today.
    fake.prompts.clear()
    shown = await run(client, app, "news", "judge")
    assert [d["title"] for d in shown["documents"]] == ["Pumps are in demand", THIRD]
    assert not any(SOFTER in prompt.user for prompt in fake.prompts)


async def test_a_changed_statement_is_read_with_its_first_day_and_says_so(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    await add_event(client)
    await keep_two(app)
    corrected = "We expect revenue to fall this year."
    await keep(app, THIRD, NEWEST.replace(FIRMER, corrected), 64)
    # What a source sends later under this address is no statement, so it changes nothing.
    await keep(app, THIRD, "This page has moved.", 64)
    shown = await run(client, app, *TEAM)
    newest = next(d for d in shown["documents"] if d["report"] == "newest")
    assert _days_ago(newest["published_at"]) == 64
    today = f"{datetime.now(UTC):%-d %b %Y}"
    title = f"{THIRD} (changed since it was published, as stored on {today})"
    assert newest["title"] == title
    assert not any(FIRMER in prompt.user for prompt in fake.prompts)
    readers = [prompt for prompt in fake.prompts if corrected in prompt.user]
    assert readers
    assert all(title in prompt.user for prompt in readers)
    # Whoever gets a copy of the documents learns the same.
    copied = await run(client, app, "judge", documents_of_run=shown["id"])
    assert copied["documents"] == shown["documents"]


async def test_a_statement_that_comes_in_stages_is_read_in_full(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    await add_event(client)
    body = statement("Orders were as strong as before.")
    # The first version passes as a statement, but the outlook is still missing.
    await keep(app, THIRD, body, 64)
    await keep(app, THIRD, f"{body}\nOutlook\n{FIRMER}", 64)
    await keep(app, SECOND, f"{body}\nOutlook\n{SOFTER}", 155)
    shown = await run(client, app, *TEAM)
    (claim,) = of(shown, "changes")["claims"]
    assert claim["change"]["before"]["text"] == SOFTER
    assert claim["change"]["after"]["text"] == FIRMER
    # More of the same words is no change of them.
    assert {THIRD, SECOND} == {d["title"] for d in shown["documents"]}


async def test_an_old_statement_that_is_stored_in_full_today_is_not_the_newest(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    await add_event(client)
    await keep(app, "Pumps are in demand", "Everybody wants pumps.", 3)
    # Without a text, a source has sent the title alone.
    await keep(app, SECOND, SECOND, 155)
    await keep(app, SECOND, EARLIER, 155)
    alone = await run(client, app, *TEAM)
    assert [d["title"] for d in alone["documents"]] == ["Pumps are in demand"]
    assert of(alone, "changes")["reason"] == own_reports.NONE_STORED

    await keep(app, THIRD, NEWEST, 64)
    shown = await run(client, app, *TEAM)
    assert [
        (d["title"], d["report"], _days_ago(d["published_at"])) for d in shown["documents"]
    ] == [
        ("Pumps are in demand", None, 3),
        (THIRD, "newest", 64),
        (SECOND, "earlier", 155),
    ]


async def test_a_change_after_the_start_of_a_run_is_not_known_to_it(
    client: AsyncClient, app: FastAPI
) -> None:
    await add_event(client)
    await keep_two(app)
    before = datetime.now(UTC)
    await keep(app, THIRD, NEWEST.replace(FIRMER, "We expect revenue to fall this year."), 64)
    async with app.state.sessions() as session:
        then = await choose_documents(session, 1, before)
        now = await choose_documents(session, 1, datetime.now(UTC))
    assert THIRD in [document.title for document in then.taken]
    assert THIRD not in [document.title for document in now.taken]


def _days_ago(moment: str) -> int:
    return (datetime.now(UTC) - datetime.fromisoformat(moment)).days


async def test_two_agents_that_find_the_same_say_it_once_to_the_others(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    def answer(prompt: Prompt, _: int) -> str | None:
        same = {"kind": "outlook", "direction": "worse", "text": "Same.", "old": SOFTER}
        changes = [{**same, "new": FIRMER}] * 3
        return json.dumps({"changes": changes}) if prompt.schema_name == "changes" else None

    fake.answer = answer
    await add_event(client)
    await keep_two(app)
    shown = await run(client, app, "changes", "changes", "judge")
    both = [agent for agent in shown["agents"] if agent["role"] == "changes"]
    # Each keeps what it has found, and a repeat was no mistake.
    assert [(len(agent["claims"]), agent["claims_dropped"]) for agent in both] == [(1, 0)] * 2
    assert fake.prompts[-1].user.count("Claim by the changes agent") == 1


@pytest.mark.parametrize(
    ("message", "documents", "earlier"),
    [
        ("", 2, True),
        ("no changes analyst", 1, False),
        ("a single agent", 2, True),
        ("no analysts", 2, True),
    ],
)
async def test_the_chat_counts_what_the_team_will_read(
    client: AsyncClient, app: FastAPI, message: str, documents: int, earlier: bool
) -> None:
    await add_report(client, "Example AG", "EXA")
    await keep(app, THIRD, NEWEST, 64)
    await keep(app, SECOND, EARLIER, 155)
    draft = await say(client, f"EXA, {message}")
    reading = draft["reading"]
    assert (reading["documents"], reading["with_earlier_report"]) == (documents, earlier)
    # The estimate names the same number.
    assert f" {documents} document" in draft["estimate"]["assumptions"][0]
    started = await start(client, draft)
    assert len(started.json()["documents"]) == documents


async def test_agents_that_read_without_analysts_get_it_too(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    await add_event(client)
    await keep_two(app)
    first = await run(client, app, *TEAM)
    fake.prompts.clear()
    alone = await run(client, app, "judge")
    (prompt,) = fake.prompts
    assert EARLIER.split("\n")[0] in prompt.user
    assert prompt.user.count("This is the company's report before its newest one.") == 1

    # The model that gets the documents of the team learns the same.
    copied = await run(client, app, "judge", documents_of_run=first["id"])
    assert copied["documents"] == alone["documents"] == first["documents"]
    assert _without_mark(fake.prompts[-1]) == _without_mark(prompt)
    compared = await run(client, app, "changes", "judge", documents_of_run=first["id"])
    assert len(of(compared, "changes")["claims"]) == 3


def _without_mark(prompt: Prompt) -> str:
    mark = prompt.user.split("<<<DATA ")[1].split("\n")[0]
    return prompt.user.replace(mark, "")


async def test_a_copy_of_documents_without_the_earlier_report_is_not_compared(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    await add_event(client)
    await keep_two(app)
    first = await run(client, app, "news", "judge")
    copied = await run(client, app, "changes", "judge", documents_of_run=first["id"])
    assert of(copied, "changes")["reason"] == own_reports.NOT_READ_BY_THEM
    assert of(copied, "changes")["calls"] == 0


async def test_documents_added_by_hand_are_not_compared(client: AsyncClient, app: FastAPI) -> None:
    await add_event(client)
    await keep_two(app)
    by_hand = {
        "title": "Note",
        "url": "https://example.com/note",
        "published_at": "2026-12-01T00:00:00Z",
        "text": "A note.",
    }
    shown = await run(client, app, "changes", "judge", documents=[by_hand])
    assert of(shown, "changes")["reason"] == own_reports.BY_HAND


async def test_two_parts_of_one_filing_are_one_report(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    await add_event(client)
    for days_ago, sentence in ((64, FIRMER), (155, SOFTER)):
        at = datetime.now(UTC) - timedelta(days=days_ago)
        for part, words in enumerate((f"{sentence} And more.", "Notes to the figures."), 1):
            found = Document(
                source_id=f"{days_ago}-{part}",
                kind=Kind.FILING,
                title=f"Quarterly report {at:%Y-%m-%d}, part {part}",
                url="https://example.com/filing",
                text=words,
                published_at=at,
            )
            assert await store(app.state.sessions, 1, "made-up", found)
    shown = await run(client, app, "filings", "changes", "judge")
    assert [d["report"] for d in shown["documents"]] == ["newest"] * 2 + ["earlier"] * 2
    (compared,) = asked(fake, "You compare two reports")
    assert "The earlier report: D3, D4. The newest report: D1, D2." in compared.system


async def test_reports_that_do_not_fit_are_not_compared(client: AsyncClient, app: FastAPI) -> None:
    await add_event(client)
    room = sum(SHARES.values())
    await keep(app, "Quarterly report", NEWEST + "x" * (room // 2), 64, kind=Kind.FILING)
    await keep(app, "Quarterly  report ", EARLIER + "x" * (room // 2), 155, kind=Kind.FILING)
    shown = await run(client, app, "changes", "judge")
    assert of(shown, "changes")["reason"] == own_reports.NO_ROOM
    assert len(shown["documents"]) == 1


def paid(prompt: Prompt, _: int) -> str | None:
    """As long as an estimate expects it."""
    if is_judge(prompt):
        return None
    if prompt.schema_name == "claims":
        return json.dumps({"claims": [{"text": "x" * 200, "document": "D1"}] * 8})
    found = {"kind": "other", "direction": "worse", "text": "x" * 200}
    lines = prompt.user.split("\n")
    old, new = ([line for line in lines if line.startswith(s)] for s in ("Old ", "New "))
    changes = [
        {**found, "old": before, "new": after} for before, after in zip(old, new, strict=True)
    ]
    return json.dumps({"changes": changes})


def six(which: str) -> str:
    """Long passages, each another one."""
    return "".join(f"\n{which} {number}: {'x' * 240} a b c" for number in range(6)) + "\n"


@pytest.mark.parametrize("message", ["", "no changes analyst", "no analysts", "a single agent"])
async def test_the_estimate_matches_a_run_that_compares(settings: Settings, message: str) -> None:
    fake = PricedFake()
    fake.answer = paid
    async with serving(settings, {"fake": fake}) as client:
        app: FastAPI = client.app  # type: ignore[attr-defined]
        await add_report(client, "Example AG", "EXA")
        await keep(app, THIRD, NEWEST + six("New"), 64)
        await keep(app, SECOND, EARLIER + six("Old"), 155)
        draft = await say(client, f"EXA, {message}")
        assert draft["can_start"], draft["reason"]
        started = await start(client, draft)
        spent = await finish(client, started.json()["id"])
    agents = [agent["role"] for agent in draft["draft"]["lineup"]["agents"]]
    assert spent["calls"] == len(agents)
    estimate = draft["estimate"]
    assert spent["reserved"] <= Decimal(estimate["at_most_usd"])
    if "changes" in agents:
        assert "is compared with the one before it" in " ".join(estimate["assumptions"])
    outputs = 1500
    prices = await fake.prices("steady")
    cost = sum(prices.usual.cost(prompt.size // 4, outputs) for prompt in fake.prompts)
    assert float(estimate["estimated_usd"]) == pytest.approx(float(cost), rel=0.05)


async def test_the_estimate_leaves_out_an_agent_with_nothing_to_compare(settings: Settings) -> None:
    async with serving(settings, {"fake": PricedFake()}) as client:
        app: FastAPI = client.app  # type: ignore[attr-defined]
        await add_report(client, "Example AG", "EXA")
        await keep(app, THIRD, NEWEST, 64)
        full = (await say(client, "EXA"))["estimate"]
        without = (await say(client, "EXA, no changes analyst"))["estimate"]
    assert full["estimated_usd"] == without["estimated_usd"]
    assert own_reports.ONLY_ONE.rstrip(".") in " ".join(full["assumptions"])


async def test_one_request_gets_both_statements_and_nothing_else_from_before(
    enter: Enter,  # noqa: F811
    fake: ScriptedFake,
) -> None:
    def wire(title: str, *sentences: str, days_ago: float) -> dict[str, Any]:
        words = statement(*sentences, company="EXA AG") + "Notes to the figures.\n" * 1000 + "End."
        assert LONGEST_TEXT < len(words) < LONGEST_STATEMENT
        return article(title=title.replace("Example", "EXA"), content=words, days_ago=days_ago)

    eodhd = Eodhd(
        [
            wire(THIRD, FIRMER, days_ago=10) | {"link": "https://news.example/3.html"},
            wire(SECOND, SOFTER, days_ago=101) | {"link": "https://news.example/2.html"},
            wire(SECOND.replace("Second", "First"), SOFTER, days_ago=190),
            article(5, days_ago=5),
            article(6, days_ago=200),
            article(7, days_ago=400, title="EXA Reports Third Quarter 2025 Results"),
            article(8, days_ago=6, content="Long. " * 5000),
        ]
    )
    async with enter(EodhdNews, eodhd=eodhd) as world:
        await world.add("EXA", report_in=30)
        assert await world.collect() == {"eodhd-news": 5}
        assert len(eodhd.requests) == 1
        stored = await world.rows("SELECT title, text FROM source_documents ORDER BY id")
        ends = {title: words.endswith("End.") for title, words in stored}
        assert ends == {
            "EXA Reports First Quarter 2026 Results": True,
            "EXA Reports Second Quarter 2026 Results": True,
            "EXA Reports Third Quarter 2026 Results": True,
            "Story 5": False,
            "Story 8": False,
        }
        assert max(len(words) for title, words in stored if title == "Story 8") <= LONGEST_TEXT
        shown = await run(world.client, world.app, *TEAM)
        assert [d["title"] for d in shown["documents"] if d["report"] == "earlier"] == [
            "EXA Reports Second Quarter 2026 Results"
        ]
        assert "EXA Reports First Quarter 2026 Results" not in {
            d["title"] for d in shown["documents"]
        }
        assert len(of(shown, "changes")["claims"]) == 1


async def test_a_question_about_the_share_price_compares_too(
    settings: Settings, fake: ScriptedFake
) -> None:
    closes = FakeCloses()
    for day, close in every_day_one_percent(LAST_DAY, 420).items():
        closes.put(day, close, ticker="EXA")
    app = create_app(settings, {"fake": fake}, closes=closes)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client,
    ):
        company = await add_microsoft(client, name="Example", ticker="EXA")
        await keep_two(app)
        question = await ask_price(client, company, horizon="week")
        lineup_id = await add_lineup(client, *TEAM)
        body = {"lineup_id": lineup_id, "confirm_unscored": True}
        path = f"/api/price-questions/{question['id']}/runs"
        started = await client.post(path, json=body)
        assert started.status_code == 202, started.text
        await app.state.runner.wait(started.json()["id"])
        shown = (await client.get(f"/api/runs/{started.json()['id']}")).json()
    assert len(of(shown, "changes")["claims"]) == 3
    (compared,) = asked(fake, "You compare two reports")
    assert "EXA" in compared.user


def test_teams_and_documents_from_before_0011_stay_as_they_are(server: URL) -> None:
    name = f"stockme_test_{uuid.uuid4().hex[:12]}"
    run_on_server(server, f"CREATE DATABASE {name}")
    engine = create_engine(server.set(database=name))
    document = (
        "INSERT INTO run_documents (run_id, name, title, url, text, published_at{}) "
        "VALUES (1, 'D{}', 'T', 'https://x.example', 'x', now(){})"
    )
    agent = (
        "WITH team AS (INSERT INTO lineups (name) VALUES ('T') RETURNING id) "
        "INSERT INTO lineup_agents (lineup_id, position, role, model) "
        "SELECT id, 1, '{}', 'f' FROM team"
    )
    try:
        migrate(server.set(database=name), "0010")
        with engine.begin() as connection:
            for statement_ in [*IN_USE.split(";\n"), document.format("", 1, "")]:
                connection.execute(text(statement_))
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(text(agent.format("changes")))
        migrate(server.set(database=name), "0011")
        with engine.begin() as connection:
            assert list(connection.execute(text("SELECT report FROM run_documents"))) == [(None,)]
            assert list(connection.execute(text("SELECT role FROM lineup_agents"))) == [("judge",)]
            connection.execute(text(agent.format("changes")))
            connection.execute(text(document.format(", report", 2, ", 'earlier'")))
        for wrong in (agent.format("x"), document.format(", report", 3, ", 'x'")):
            with pytest.raises(IntegrityError), engine.begin() as connection:
                connection.execute(text(wrong))
    finally:
        engine.dispose()
        run_on_server(server, f"DROP DATABASE {name} WITH (FORCE)")
