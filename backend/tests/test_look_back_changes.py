"""Looking back on a team that compared two reports (spec 039), and on a time in which a company
published its own statement."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import IntegrityError

from stockme.forecasting.plan import Document as Read
from stockme.looking_back.material import (
    LEAST_FOR_EARLIER,
    LEAST_FOR_NEWEST,
    LEAST_FOR_OWN,
    ROOM_FOR_KNOWN,
    ROOM_FOR_LATER,
    shorten_documents,
)
from stockme.providers import Prompt
from stockme.sources import EodhdNews
from stockme.sources.documents import StoredText, published_between
from stockme.sources.eodhd_news import LONGEST_STATEMENT
from tests.conftest import migrate, run_on_server
from tests.eodhd import Enter, Eodhd, article, enter  # noqa: F401
from tests.helpers import (
    EPS_RESULT,
    ScriptedFake,
    add_event,
    add_lineup,
    add_result,
    report_is_out,
)
from tests.look_back_helpers import answering, explained, is_look_back, look_back, looks, switch
from tests.statements import FIRMER, PROMISE, RISK, SECOND, SOFTER, THIRD, statement
from tests.test_migrations import IN_USE
from tests.test_news_after_result import asked, days_since_the_last_turn, had_a_turn, reported
from tests.test_what_changed import EARLIER, NEWEST, TEAM, keep, keep_two

NO = 0.3
IDEA = {"change": "Weigh what is gone.", "agent": "changes", "effect": "Fewer surprises."}


async def scored_after_comparing(client: AsyncClient, app: FastAPI, *roles: str) -> dict[str, Any]:
    await add_event(client)
    await keep_two(app)
    lineup_id = await add_lineup(client, *(roles or TEAM))
    started = await client.post("/api/events/1/runs", json={"lineup_id": lineup_id})
    assert started.status_code == 202, started.text
    await app.state.runner.wait(started.json()["id"])
    await report_is_out(app, 1)
    await add_result(client, 1, EPS_RESULT)
    run: dict[str, Any] = (await client.get(f"/api/runs/{started.json()['id']}")).json()
    assert run["status"] == "done", run["error"]
    return run


def blocks(prompt: Prompt) -> list[str]:
    return prompt.user.split("<<<DATA ")


async def test_both_passages_and_whose_report_it_is(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    points = [{"text": "The promise was gone.", "source": "C5"}]
    fake.answer = answering(NO, explained(points=points, ideas=[IDEA]))
    run = await scored_after_comparing(client, app)
    shown = (await look_back(client, app, run))["newest"]
    prompt = fake.prompts[-1]
    assert is_look_back(prompt)

    mark = blocks(prompt)[1].split("\n")[0]
    checked = "This service, and not an agent, has found these words in it"
    assert (
        "Kind: outlook. For the company: unclear.\n\nWritten by the fake provider.\n"
        f"DATA {mark}>>>\nThe earlier report, document D3 of "
    ) in prompt.user
    for passage in (SOFTER, FIRMER, PROMISE, RISK):
        assert f"{checked}:\n<<<DATA {mark}\n{passage}\nDATA {mark}>>>" in prompt.user
    assert prompt.user.count("the agent says that this is not in it") == 2

    of_its_own = "Known before the lock, but of the team only to the changes agent"
    [earlier] = [block for block in blocks(prompt) if of_its_own in block]
    assert SECOND in earlier
    assert "This is the company's report before its newest one." in earlier
    assert shown["idea"]["agent"] == "changes"
    assert (shown["points"][0]["role"], shown["points"][0]["title"]) == ("changes", SECOND)


async def test_without_analysts_everybody_has_read_the_earlier_report(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    fake.answer = answering(NO, explained(points=[]))
    run = await scored_after_comparing(client, app, "judge")
    await look_back(client, app, run)
    assert "This is the company's report before its newest one." in fake.prompts[-1].user
    assert "only to the changes agent" not in fake.prompts[-1].user


async def between(app: FastAPI, after: float, until: float = 0, most: int = 40) -> list[StoredText]:
    """What became public between so many days ago and so many days ago."""
    now = datetime.now(UTC)
    async with app.state.sessions() as session:
        found = await published_between(
            session, 1, now - timedelta(days=after), now - timedelta(days=until), most
        )
    return [document for document, _ in found]


async def test_a_statement_from_before_the_lock_is_no_news_when_it_is_stored_again(
    client: AsyncClient, app: FastAPI
) -> None:
    await add_event(client)
    await keep(app, THIRD, NEWEST, 3)
    await keep(app, THIRD, NEWEST.replace(FIRMER, "We expect revenue to fall this year."), 3)
    # In stages: the title alone before the lock, and the rest only today.
    await keep(app, SECOND, SECOND, 3)
    await keep(app, SECOND, EARLIER, 3)
    await keep(app, "Pumps are in demand", "Everybody wants pumps.", 1)
    assert [d.title for d in await between(app, after=2)] == ["Pumps are in demand"]


async def test_a_statement_from_after_the_lock_is_read_in_full(
    client: AsyncClient, app: FastAPI
) -> None:
    await add_event(client)
    await keep(app, THIRD, THIRD, 1)
    await keep(app, THIRD, NEWEST, 1)
    # What a source sends later under this address is no statement.
    await keep(app, THIRD, "This page has moved.", 1)
    for number in range(3):
        await keep(app, f"Example story {number}", "Pumps.", 0.1 * number + 0.1)
    [first, statement_] = await between(app, after=2, most=2)
    assert first.title == "Example story 0"
    assert (statement_.title, statement_.text) == (THIRD, NEWEST)
    assert abs(datetime.now(UTC) - timedelta(days=1) - statement_.published_at) < timedelta(hours=1)
    # At the end of a time in the past, only what was stored by then can have been known.
    assert [d.text for d in await between(app, after=2, until=0.5)] == [THIRD]


def read(name: str, size: int) -> Read:
    return Read(name, name, "https://example.com", datetime.now(UTC), "x" * size)


def test_the_earlier_report_gives_way_to_the_others() -> None:
    def sizes(*wanted: int) -> list[int]:
        documents = [read(f"D{n}", size) for n, size in enumerate(wanted)]
        cut = shorten_documents(documents, ROOM_FOR_KNOWN, [({"D0"}, LEAST_FOR_EARLIER)])
        return [d.text.count("x") for d in cut]

    assert sizes(LONGEST_STATEMENT, LONGEST_STATEMENT) == [10_000, 60_000]
    assert sizes(LONGEST_STATEMENT, 20_000) == [50_000, 20_000]
    assert sizes(5_000, LONGEST_STATEMENT) == [5_000, 65_000]


@pytest.mark.parametrize(
    ("articles", "newest", "earlier"),
    [(30, 25_000, 10_000), (10, 40_000, 10_000), (0, 60_000, 10_000)],
)
def test_the_newest_report_keeps_more_than_the_earlier_one(
    articles: int, newest: int, earlier: int
) -> None:
    documents = [
        read("D1", LONGEST_STATEMENT),
        *(read(f"D{n}", 2_000) for n in range(3, 3 + articles)),
        read("D2", LONGEST_STATEMENT),
    ]
    apart = [({"D1"}, LEAST_FOR_NEWEST), ({"D2"}, LEAST_FOR_EARLIER)]
    cut = shorten_documents(documents, ROOM_FOR_KNOWN, apart)
    sizes = {d.name: d.text.count("x") for d in cut}
    assert (sizes["D1"], sizes["D2"]) == (newest, earlier)
    assert ROOM_FOR_KNOWN - 30 < sum(sizes.values()) <= ROOM_FOR_KNOWN
    # A short newest one leaves its room to the earlier one.
    documents[0] = read("D1", 1_000)
    short = shorten_documents(documents, ROOM_FOR_KNOWN, apart)
    assert short[0].text == documents[0].text
    assert short[-1].text.count("x") == max(10_000, 69_000 - 2_000 * articles)


def test_many_articles_do_not_take_the_place_of_the_statement_about_the_result() -> None:
    later = [read("L1", LONGEST_STATEMENT), *(read(f"L{n}", 3_000) for n in range(2, 41))]
    cut = shorten_documents(later, ROOM_FOR_LATER, [({"L1"}, LEAST_FOR_OWN)])
    assert len(cut[0].text) > LEAST_FOR_OWN
    assert sum(d.text.count("x") for d in cut) <= ROOM_FOR_LATER
    none = shorten_documents([], ROOM_FOR_LATER, [(set(), LEAST_FOR_OWN)])
    assert none == ()


async def test_one_request_brings_the_reports_and_what_came_after_the_result(
    enter: Enter,  # noqa: F811
    fake: ScriptedFake,
) -> None:
    fake.answer = answering(NO, explained(points=[]))

    def wire(title: str, *sentences: str, days_ago: float) -> dict[str, Any]:
        words = (
            statement(*sentences, company="Example AG") + "Notes to the figures.\n" * 1000 + "End."
        )
        return article(title=title, content=words, days_ago=days_ago)

    eodhd = Eodhd(
        [
            wire(THIRD, FIRMER, days_ago=3) | {"link": "https://news.example/3.html"},
            wire(SECOND, SOFTER, days_ago=94) | {"link": "https://news.example/2.html"},
        ]
    )
    async with enter(EodhdNews, eodhd=eodhd, eodhd_news_calls=10) as world:
        await switch(world.client)
        await reported(world, ticker="REP", days_ago=3)
        await world.add("AHEAD", report_in=30)
        await had_a_turn(world, "AHEAD", "REP")
        await days_since_the_last_turn(world, 4)
        assert await asked(world) == ["REP"]
        stored = await world.rows("SELECT text FROM source_documents ORDER BY published_at")
        assert [words.endswith("End.") for (words,) in stored] == [True, True]
        [run] = await world.rows("SELECT id, event_id FROM runs")
        forecast = await looks(world.client, {"id": run[0], "event_id": run[1]})
        response = await world.client.post(
            f"/api/looking-back/forecasts/{forecast['forecast_id']}",
            json={"model": "fake:steady", "at_most_usd": "0"},
        )
        assert response.status_code == 202, response.text
        await world.app.state.look_backs.wait(response.json()["id"])
        prompt = fake.prompts[-1]
        assert is_look_back(prompt)
        # The statement about the result, and not the one from the quarter before.
        assert "Published after the lock\nDocument L1\nTitle: Example Reports Third" in prompt.user
        assert "L2" not in prompt.user
        assert SOFTER not in prompt.user


def test_what_was_there_before_0011_and_0012_stays_as_it_is(server: URL) -> None:
    name = f"stockme_test_{uuid.uuid4().hex[:12]}"
    run_on_server(server, f"CREATE DATABASE {name}")
    engine = create_engine(server.set(database=name))
    kept = ("runs", "run_agents", "agent_calls", "lineups", "earnings_events", "budget_limits")

    def rows() -> dict[str, list[str]]:
        with engine.connect() as connection:
            return {
                table: list(connection.scalars(text(f"SELECT t::text FROM {table} t ORDER BY 1")))
                for table in kept
            }

    try:
        migrate(server.set(database=name), "0010")
        with engine.begin() as connection:
            for line in IN_USE.split(";\n"):
                connection.execute(text(line))
        before = rows()
        assert before["agent_calls"]
        migrate(server.set(database=name), "0012")
        assert rows() == before
        with engine.connect() as connection:
            assert not list(connection.execute(text("SELECT id FROM look_backs")))
            # Nobody has turned it on.
            assert not list(connection.execute(text("SELECT id FROM look_back_switches")))
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                text("INSERT INTO look_back_switches (is_on, model) VALUES (true, 'm')")
            )
    finally:
        engine.dispose()
        run_on_server(server, f"DROP DATABASE {name} WITH (FORCE)")
