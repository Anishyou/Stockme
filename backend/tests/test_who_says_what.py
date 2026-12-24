"""Our agents, Polymarket and one model alone beside each other, for one question."""

import json
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text

from stockme.config import Settings
from stockme.lab.records import Asked, KnownResult, LockedForecast, Records
from stockme.lab.who import Chance, WhoSaysWhat, choose, points, who_says_what
from stockme.main import create_app
from stockme.markets import MarketPrice
from stockme.models import Question
from stockme.sources import Http
from tests.helpers import (
    EPS_RESULT,
    INDEX_RESULT,
    PaidFake,
    ScriptedFake,
    add_event,
    add_lineup,
    add_result,
    document,
    report_is_out,
)
from tests.price_helpers import (
    LAST_DAY,
    NEW_YORK,
    FakeCloses,
    add_microsoft,
    ask_price,
    forecast_price,
    let_the_day_end,
    move_lock,
)
from tests.test_price_questions import NEXT_WEEK, PAID, Market

TEAM = ("news", "judge", "judge", "judge")
LOCKED = datetime(2027, 1, 4, 15, tzinfo=UTC)
CLOSED = datetime(2027, 1, 11, 21, tzinfo=UTC)
LEVEL = Asked(("USD",), Decimal(100))


def locked(number: int, median: float, **changes: Any) -> LockedForecast:
    """Each of a version of its own, one minute after the other."""
    forecast = LockedForecast(
        id=number,
        run_id=number,
        event_id=1,
        version=f"{number}:p1",
        lineup_id=number,
        asked=LEVEL,
        median=median,
        geometric_mean=median,
        mean=median,
        locked_at=LOCKED + timedelta(minutes=number),
        locked_in_time=True,
        reported=False,
        bells=0,
    )
    return replace(forecast, **changes)


def saved(price: str, volume: int = 5000) -> MarketPrice:
    chance = Decimal(price)
    return MarketPrice(
        status="saved",
        price=chance,
        bid=chance,
        ask=chance,
        volume=Decimal(volume),
        liquidity=Decimal(5000),
    )


def compared(
    *forecasts: LockedForecast,
    market: MarketPrice | None = None,
    close: str | None = None,
    question: Question = Question.CLOSES_ABOVE,
) -> WhoSaysWhat:
    results = {}
    if close:
        known = KnownResult(1, "US", CLOSED, ("USD",), Decimal(close), None, LEVEL, "2027-01")
        results = {1: known}
    return who_says_what(
        Records((), forecasts, results),
        question,
        choose(forecasts),
        market,
        looking=False,
        model_running=False,
        chance=Chance.FAIR,
        known_on=date(2027, 1, 11),
    )


@pytest.mark.parametrize(
    ("agents", "market", "alone", "sentence"),
    [
        (0.62, "0.55", 0.58, "The agents are 7 points more confident than Polymarket."),
        (0.55, "0.56", None, "The agents are 1 point less confident than Polymarket."),
        # On the other side of 50%, less of a chance is not less confidence.
        (0.3, "0.45", None, "The agents put the chance 15 points lower than Polymarket."),
        (0.62, "0.45", None, "The agents put the chance 17 points higher than Polymarket."),
        # A page shows 62% for both.
        (0.621, "0.6249", None, "The agents and Polymarket say the same."),
        (0.62, None, 0.7, "The agents are 8 points less confident than one model alone."),
    ],
)
def test_how_they_differ_is_said_in_one_sentence(
    agents: float, market: str | None, alone: float | None, sentence: str
) -> None:
    others = [locked(2, alone, one_model="a:b")] if alone else []
    said = compared(locked(1, agents), *others, market=saved(market) if market else None)
    assert said.text == f"{sentence} On 11 Jan we see who was closer."
    assert (said.answer, said.closest) == (None, [])


@pytest.mark.parametrize(
    ("agents", "market", "alone", "close", "closest", "sentence"),
    [
        (0.62, "0.55", 0.58, "101", ["agents"], "The agents were closest."),
        (0.62, "0.55", 0.58, "99", ["polymarket"], "Polymarket was closest."),
        (0.62, "0.55", 0.7, "101", ["one_model"], "One model alone was closest."),
        (0.62, "0.55", None, "101", ["agents"], "The agents were closer than Polymarket."),
        # Exactly the level is a no.
        (0.62, "0.55", None, "100", ["polymarket"], "Polymarket was closer than the agents."),
        (0.62, None, 0.7, "99", ["agents"], "The agents were closer than one model alone."),
        (
            *(0.6, "0.6", None, "99", ["agents", "polymarket"]),
            "The agents and Polymarket were equally close.",
        ),
        (
            *(0.6, "0.5", 0.6, "101", ["agents", "one_model"]),
            "The agents and one model alone were equally close, and closer than Polymarket.",
        ),
        (
            *(0.6, "0.6", 0.6, "99", ["agents", "polymarket", "one_model"]),
            "All three were equally close.",
        ),
        (
            *(0.6, None, None, "99", []),
            "Nobody else gave an answer that counts, so there is nobody to compare with.",
        ),
    ],
)
def test_who_was_closer(
    agents: float,
    market: str | None,
    alone: float | None,
    close: str,
    closest: list[str],
    sentence: str,
) -> None:
    others = [locked(2, alone, one_model="a:b")] if alone else []
    price = saved(market) if market else None
    said = compared(locked(1, agents), *others, market=price, close=close)
    assert (said.closest, said.text) == (closest, sentence)
    assert said.answer is (Decimal(close) > 100)
    for saying, chance in zip(said.sayings.values(), (agents, market, alone), strict=True):
        away = None if chance is None else points(Decimal(str(chance)))
        if away is not None and said.answer:
            away = 100 - away
        assert saying.off_by == away


def test_a_price_with_little_trading_is_shown_and_does_not_count() -> None:
    before = compared(locked(1, 0.62), market=saved("0.55", volume=999))
    assert before.text == (
        "The agents are 7 points more confident than Polymarket. That answer does not count."
    )
    after = compared(locked(1, 0.62), market=saved("0.55", volume=999), close="99")
    saying = after.sayings[list(after.sayings)[1]]
    assert (saying.chance, saying.counts, saying.off_by) == (Decimal("0.55"), False, 55)
    assert str(saying.note).startswith("Few people trade this")
    assert after.closest == []
    # If somebody else counts, the sentence is about them.
    alone = locked(2, 0.6, one_model="a:b")
    third = compared(locked(1, 0.62), alone, market=saved("0.55", volume=999))
    assert third.text.startswith("The agents are 2 points more confident than one model alone. On")


def test_the_choice_only_looks_at_who_locked_when_and_was_asked_what() -> None:
    fake = locked(1, 0.9, made_up=True)
    alone = [locked(n, 0.1 * n, one_model=f"a:{n}") for n in (2, 3)]
    late = locked(4, 0.4, locked_in_time=False)
    teams = [locked(n, 0.1 * n) for n in (5, 6)]
    again = locked(7, 0.7, version="5:p1")
    chosen = choose([fake, *alone, late, *teams, again])
    assert (chosen.agents, chosen.agent_versions) == (teams[0], 2)
    assert (chosen.one_model, chosen.made_up) == (alone[0], False)

    # Whatever they say, and whatever comes of it.
    turned = [replace(f, median=1 - f.median, reported=True) for f in (fake, *alone, late, *teams)]
    other = choose(turned)
    assert (other.agents, other.one_model) == (turned[4], turned[1])

    # The first of them was asked something else.
    asked = replace(alone[0], asked=Asked(("USD",), Decimal(99)))
    assert choose([asked, alone[1], *teams]).one_model == alone[1]
    only = choose([asked, *teams])
    assert (only.one_model, only.asked_otherwise) == (None, True)

    # A fake one is no measure for real agents, but better than nothing for fake ones.
    fake_alone = locked(1, 0.9, made_up=True, one_model="fake:x")
    assert choose([fake_alone, *teams]).one_model is None
    chosen = choose([fake_alone, replace(teams[0], made_up=True)])
    assert (chosen.one_model, chosen.made_up) == (fake_alone, True)
    assert choose([]).made_up is False


def test_one_model_that_could_know_more_does_not_count() -> None:
    said = compared(locked(1, 0.62), locked(2, 0.9, one_model="a:b", bells=1), close="101")
    saying = said.sayings[list(said.sayings)[2]]
    assert (saying.chance, saying.counts, said.closest) == (Decimal("0.9"), False, [])
    assert "could know more" in str(saying.note)


# From here on with the whole app. The names of the fixtures are those of the other tests.


@pytest.fixture
def closes() -> FakeCloses:
    closes = FakeCloses()
    closes.put(LAST_DAY, "420")
    return closes


@pytest.fixture
def market() -> Market:
    return Market()


@pytest.fixture
def paid() -> PaidFake:
    return PaidFake()


@pytest.fixture
async def app(
    settings: Settings, fake: ScriptedFake, paid: PaidFake, closes: FakeCloses, market: Market
) -> AsyncIterator[FastAPI]:
    settings = settings.model_copy(update={"save_market_prices": True})
    http = Http(httpx.MockTransport(market), pauses=(0.0, 0.0))
    app = create_app(settings, {"fake": fake, "openrouter": paid}, http, closes=closes)
    async with app.router.lifespan_context(app):
        app.state.runner.tools = replace(app.state.runner.tools, pauses=(0.0, 0.0))
        yield app


def says(paid: PaidFake, *chances: float) -> None:
    """The judges say these one after the other."""
    answers: Iterator[float] = iter(chances)

    def answer(prompt: Any, _: int) -> str | None:
        if prompt.schema_name != "verdict":
            return None
        chance = next(answers)
        said = {"yes": chance, "no": 1 - chance}
        asked = [name for name in prompt.schema["properties"] if name != "reason"]
        return json.dumps({"reason": "Because."} | dict.fromkeys(asked, said))

    paid.answer = answer


async def get(client: AsyncClient, path: str, **params: Any) -> Any:
    response = await client.get(f"/api/{path}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def test_from_the_first_lock_to_who_was_closer(
    client: AsyncClient, app: FastAPI, paid: PaidFake, market: Market, closes: FakeCloses
) -> None:
    await client.put("/api/budget", json={"limit_usd": "100"})
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    path = f"price-questions/{question['id']}/who-says-what"
    empty = await get(client, path)
    assert empty["text"] == "Nobody has locked a forecast yet."
    assert (empty["made_up"], empty["agents"]["run_id"], empty["agents"]["versions"]) == (
        *(False, None, 0),
    )
    assert (empty["polymarket"]["market"], empty["one_model"]["can_ask"]) == (None, True)

    says(paid, 0.6, 0.62, 0.7)
    team = await forecast_price(
        client, app, question["id"], await add_lineup(client, *TEAM, model=PAID)
    )
    asked, called = len(market.requests), len(paid.prompts)
    shown = await get(client, path)
    assert shown["agents"] == {
        "chance": "0.620000",
        "counts": True,
        "note": None,
        "off_by": None,
        "run_id": team["id"],
        "version": team["version"],
        "locked_at": team["forecasts"][0]["locked_at"],
        "versions": 1,
    }
    assert shown["polymarket"] == {
        "chance": "0.432100",
        "counts": True,
        "note": None,
        "off_by": None,
        "market": team["forecasts"][0]["market"],
    }
    assert shown["one_model"] == {
        "chance": None,
        "counts": False,
        "note": "No model has answered this alone. It can still be asked.",
        "off_by": None,
        "status": "none",
        "model": None,
        "run_id": None,
        "version": None,
        "locked_at": None,
        "can_ask": True,
    }
    day = date.fromisoformat(question["day"])
    assert shown["text"] == (
        "The agents put the chance 19 points higher than Polymarket. "
        f"On {day.day} {day:%b} we see who was closer."
    )
    # Looking starts nothing and asks nobody.
    assert (len(market.requests), len(paid.prompts)) == (asked, called)
    assert len(await get(client, f"price-questions/{question['id']}/runs")) == 1

    # One model alone, and what the page says while it works.
    meanwhile: list[dict[str, Any]] = []

    async def look() -> None:
        meanwhile.append((await get(client, path))["one_model"])

    paid.answer = lambda _, __: look()
    lineup_id = await add_lineup(client, "judge", model=PAID)
    first = await forecast_price(client, app, question["id"], lineup_id)
    assert [(m["status"], m["can_ask"], m["chance"]) for m in meanwhile] == [
        ("running", False, None)
    ]
    says(paid, 0.99)
    other = await add_lineup(client, "judge", model="openrouter:vendor/other")
    await forecast_price(client, app, question["id"], other)
    alone = (await get(client, path))["one_model"]
    assert (alone["status"], alone["model"], alone["run_id"]) == ("locked", PAID, first["id"])
    assert alone["chance"] == first["forecasts"][0]["median"]
    assert (alone["counts"], alone["can_ask"]) == (True, False)
    # The number of the question stays that of the agents.
    listed = (await get(client, f"price-questions/{question['id']}"))["forecast"]
    assert (listed["run_id"], listed["versions"], listed["one_model"]) == (team["id"], 1, None)

    await let_the_day_end(app, question["id"])
    waiting = await get(client, path)
    assert waiting["text"].endswith("Polymarket. The result is not recorded yet.")
    closes.put(NEXT_WEEK, "419")
    assert await app.state.recorder.record_due() == 1
    after = await get(client, path)
    assert (after["answer"], after["agents"]["off_by"], after["polymarket"]["off_by"]) == (
        *(False, 62, 43),
    )
    percent = points(Decimal(alone["chance"]))
    assert after["one_model"]["off_by"] == percent
    assert after["closest"] == (["one_model"] if percent < 43 else ["polymarket"])

    # The Lab says the same, with the exact numbers.
    topic = {"question": "closes_above", "horizon": "week"}
    board = await get(client, "lab/scoreboard", **topic)
    assert [v["one_model"] for v in board["versions"]] == ["openrouter:vendor/other", PAID, None]
    lab = await get(client, "lab/beside", **topic, version=team["version"])
    assert (lab["horizon"], lab["level"], lab["version"]["events"]) == ("week", "last_close", 1)
    base, polymarket, newer, older = lab["beside"]
    assert (base["who"], base["mean_errors"]) == ("base_rate", None)
    [missing] = base["left_out"]
    assert (missing["events"], missing["reason"]) in ((1, "closes_missing"), (1, "during_trading"))
    assert polymarket["mean_errors"] == {
        "version": pytest.approx(0.62**2),
        "other": pytest.approx(0.4321**2),
    }
    assert (polymarket["other"], polymarket["left_out"]) == (None, [])
    assert polymarket["comparison"]["verdict"] == "not_enough_data"
    assert [one["other"]["one_model"] for one in (newer, older)] == [
        "openrouter:vendor/other",
        PAID,
    ]
    assert older["mean_errors"]["other"] == pytest.approx(float(alone["chance"]) ** 2)
    unknown = {**topic, "version": "99:p1"}
    assert (await client.get("/api/lab/beside", params=unknown)).status_code == 404


async def test_one_model_that_was_first_steps_back_for_the_agents(
    client: AsyncClient, app: FastAPI
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    alone = await forecast_price(client, app, question["id"], await add_lineup(client, "judge"))
    path = f"price-questions/{question['id']}"
    listed = (await get(client, path))["forecast"]
    assert (listed["run_id"], listed["one_model"]) == (alone["id"], "fake:steady")
    said = await get(client, f"{path}/who-says-what")
    assert (said["made_up"], said["agents"]["chance"]) == (True, None)
    assert said["text"] == "Only one model alone has answered so far."
    assert said["polymarket"]["market"]["status"] == "not_asked"

    team = await forecast_price(client, app, question["id"], await add_lineup(client, *TEAM))
    listed = (await get(client, path))["forecast"]
    assert (listed["run_id"], listed["one_model"]) == (team["id"], None)
    said = await get(client, f"{path}/who-says-what")
    assert (said["agents"]["run_id"], said["one_model"]["run_id"]) == (team["id"], alone["id"])


async def test_an_offer_says_if_the_answer_would_no_longer_count(
    client: AsyncClient, app: FastAPI
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    run = await forecast_price(client, app, question["id"], await add_lineup(client, *TEAM))
    path = f"price-questions/{question['id']}/who-says-what"
    assert (await get(client, path))["one_model"]["note"].endswith("It can still be asked.")
    # As if a whole session lay between that lock and now. No test can wait for one.
    next_close = NEW_YORK.closing(next(NEW_YORK.sessions_after(LAST_DAY)))
    await move_lock(app, run["id"], next_close + timedelta(minutes=1))
    offered = (await get(client, path))["one_model"]
    assert offered["can_ask"] is True
    assert "So its answer would be shown and not count" in offered["note"]
    await let_the_day_end(app, question["id"], lock_ago=60)
    offered = (await get(client, path))["one_model"]
    assert (offered["can_ask"], offered["note"]) == (
        False,
        "No model has answered this alone. Now it is too late to ask.",
    )


async def test_a_report_has_one_comparison_for_each_question(
    client: AsyncClient, app: FastAPI, paid: PaidFake, market: Market
) -> None:
    await client.put("/api/budget", json={"limit_usd": "100"})
    event_id = await add_event(client)
    path = f"events/{event_id}/who-says-what"

    async def run(*roles: str) -> dict[str, Any]:
        lineup_id = await add_lineup(client, *roles, model=PAID)
        body = {"lineup_id": lineup_id, "documents": [document()]}
        started = await client.post(f"/api/events/{event_id}/runs", json=body)
        assert started.status_code == 202, started.text
        await app.state.runner.wait(started.json()["id"])
        shown: dict[str, Any] = await get(client, f"runs/{started.json()['id']}")
        return shown

    says(paid, 0.6, 0.62, 0.7, 0.8)
    team = await run(*TEAM)
    eps, index = await get(client, path)
    assert (eps["question"], index["question"]) == ("eps_beat", "beats_index")
    assert eps["polymarket"]["market"]["status"] == "not_covered"  # A German company.
    assert "only asks about US companies" in eps["polymarket"]["note"]
    assert (index["polymarket"]["market"], index["polymarket"]["note"]) == (
        None,
        "Polymarket does not ask whether a share beats its index.",
    )
    assert eps["text"] == "There is nobody to compare the agents with yet."
    assert market.requests == []

    # With another estimate, one model alone would answer another question.
    await client.patch(f"/api/events/{event_id}", json={"eps_estimate": "1.6"})
    eps, index = await get(client, path)
    assert (eps["one_model"]["can_ask"], index["one_model"]["can_ask"]) == (False, True)
    assert "can no longer be asked the same" in eps["one_model"]["note"]
    alone = await run("judge")
    eps, index = await get(client, path)
    assert (eps["one_model"]["status"], eps["one_model"]["chance"]) == ("other_question", None)
    assert (index["one_model"]["status"], index["one_model"]["run_id"]) == ("locked", alone["id"])
    assert index["agents"]["run_id"] == team["id"]

    await report_is_out(app, event_id)
    await add_result(client, event_id, INDEX_RESULT)
    await add_result(client, event_id, {**EPS_RESULT, "eps_basis": "adjusted"})
    eps, index = await get(client, path)
    assert (index["answer"], index["closest"]) == (True, ["one_model"])
    assert index["text"] == "One model alone was closer than the agents."
    # A result on another basis answers nobody.
    assert (eps["answer"], eps["closest"]) == (None, [])


async def test_a_report_without_an_estimate_has_one_question(
    client: AsyncClient, app: FastAPI
) -> None:
    event_id = await add_event(client, eps_estimate=None)
    [index] = await get(client, f"events/{event_id}/who-says-what")
    assert (index["question"], index["agents"]["chance"]) == ("beats_index", None)


async def test_what_does_not_exist_is_not_found(client: AsyncClient) -> None:
    for kind in ("events", "price-questions"):
        assert (await client.get(f"/api/{kind}/7/who-says-what")).status_code == 404


async def test_one_judge_alone_reads_the_documents_themselves(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    """Or it would answer from nothing, and be no measure for a team. A judge of a team reads
    what the others found instead."""
    long = f"Sales rose by 4%. {'And so on. ' * 5000}The dividend stays."
    papers = [document(text=long), document(title="News", text="A second factory opens.")]
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    event_id = await add_event(client)
    for path in (f"price-questions/{question['id']}", f"events/{event_id}"):
        read = {}
        for roles in (("judge",), ("news", "judge")):
            fake.prompts.clear()
            body = {"lineup_id": await add_lineup(client, *roles), "documents": papers}
            started = await client.post(f"/api/{path}/runs", json=body)
            assert started.status_code == 202, started.text
            await app.state.runner.wait(started.json()["id"])
            read[roles] = [prompt.user for prompt in fake.prompts]
        [alone] = read["judge",]
        news, judge = read["news", "judge"]
        for paper in papers:
            assert paper["text"] in alone
            assert paper["text"] in news
            assert paper["text"] not in judge


async def test_no_agent_sees_what_the_others_said(
    client: AsyncClient, app: FastAPI, paid: PaidFake
) -> None:
    """One model alone runs last here, when everything else is locked and has been looked at."""
    await client.put("/api/budget", json={"limit_usd": "100"})
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    says(paid, 0.6136, 0.6136, 0.6136)
    await forecast_price(client, app, question["id"], await add_lineup(client, *TEAM, model=PAID))
    path = f"price-questions/{question['id']}/who-says-what"
    shown = await get(client, path)
    assert (shown["agents"]["chance"], shown["polymarket"]["chance"]) == ("0.613600", "0.432100")
    paid.prompts.clear()
    says(paid, 0.5)
    alone = await forecast_price(
        client, app, question["id"], await add_lineup(client, "judge", model=PAID)
    )
    [prompt] = paid.prompts
    read = f"{prompt.system}\n{prompt.user}\n{prompt.schema}"
    async with app.state.sessions() as session:
        for table in ("run_documents", "run_agents", "agent_calls"):
            query = text(f"SELECT t::text FROM {table} t WHERE run_id = {alone['id']}")
            read += "\n".join(await session.scalars(query))
    for trace in ("0.6136", "0.4321", "0.4311", "98765", "87654", "olymarket"):
        assert trace not in read
