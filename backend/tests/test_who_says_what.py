"""Our agents, Polymarket and one model alone beside each other, for one question."""

import json
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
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
from stockme.lab.who import Chance, Voice, WhoSaysWhat, choose, points, who_says_what
from stockme.main import create_app
from stockme.markets import MarketPrice
from stockme.models import Question
from stockme.sources import Http
from stockme.sources.documents import Document
from stockme.sources.documents import store as store_document
from stockme.sources.models import Kind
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
    every_day_one_percent,
    forecast_price,
    let_the_day_end,
    move_lock,
)
from tests.test_earlier_reports import BERLIN, Page
from tests.test_price_history import same
from tests.test_price_history import store as store_prices
from tests.test_price_questions import NEXT_WEEK, PAID, Market

TEAM = ("news", "judge", "judge", "judge")
QUESTIONS = ("eps_beat", "beats_index")
LOCKED = datetime(2027, 1, 4, 15, tzinfo=UTC)
CLOSED = datetime(2027, 1, 11, 21, tzinfo=UTC)
LEVEL = Asked(("USD",), Decimal(100))
TIE = (["agents", "polymarket"], "The agents and Polymarket were equally close.")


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
        read="the same",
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
        # And here 63% for both, because it rounds a half up.
        (0.625, "0.63", None, "The agents and Polymarket say the same."),
        # Near 50% it shows more digits, because the two sides are two answers.
        (0.496, "0.504", None, "The agents put the chance 0.8 points lower than Polymarket."),
        (0.504, "0.5", None, "The agents are 0.4 points more confident than Polymarket."),
        (0.62, "0.504", None, "The agents are 11.6 points more confident than Polymarket."),
        (0.504, "0.5043", None, "The agents and Polymarket say the same."),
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
        (0.6, "0.6", None, "99", *TIE),
        (
            *(0.6, "0.5", 0.6, "101", ["agents", "one_model"]),
            "The agents and one model alone were equally close, and closer than Polymarket.",
        ),
        (
            *(0.6, "0.6", 0.6, "99", ["agents", "polymarket", "one_model"]),
            "All three were equally close.",
        ),
        # 49.6% and 50.4% are not the same on a page, so nobody can call them equally close.
        (0.496, "0.504", None, "101", ["polymarket"], "Polymarket was closer than the agents."),
        (0.496, "0.504", None, "99", ["agents"], "The agents were closer than Polymarket."),
        (0.625, "0.63", None, "99", *TIE),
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


@pytest.mark.parametrize(
    ("chance", "percent"),
    [
        # The same as in frontend/src/lib/decimal.test.ts, for what a page shows.
        *(("0.69", "69"), ("0.625", "63"), ("0.605", "61"), ("0.004", "0"), ("1", "100")),
        *(("0.5", "50"), ("0.500000", "50"), ("0.495", "49.5"), ("0.496", "49.6")),
        *(("0.494", "49"), ("0.504", "50.4"), ("0.505", "51")),
        *(("0.4999", "49.99"), ("0.50001", "50.001"), ("0.500001", "50.0001")),
    ],
)
def test_the_points_are_those_of_the_page(chance: str, percent: str) -> None:
    assert str(points(Decimal(chance))) == percent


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

    # The price of Polymarket is the one beside our agents, whoever locked first.
    assert chosen.beside_market == teams[0]
    assert choose(alone).beside_market == alone[0]

    # The first of them was asked something else, and before the agents.
    asked = replace(alone[0], asked=Asked(("USD",), Decimal(99)))
    only = choose([asked, *teams])
    assert (only.one_model, only.asked_otherwise) == (None, True)

    # A fake one is no measure for real agents, but better than nothing for fake ones.
    fake_alone = locked(1, 0.9, made_up=True, one_model="fake:x")
    assert choose([fake_alone, *teams]).one_model is None
    chosen = choose([fake_alone, replace(teams[0], made_up=True)])
    assert (chosen.one_model, chosen.made_up) == (fake_alone, True)
    assert choose([]).made_up is False


@pytest.mark.parametrize(
    ("changes", "note"),
    [
        (
            {"bells": 1},
            "The exchange opened or closed between the two locks, so one of them could know more. "
            "It does not count.",
        ),
        (
            {"read": "something else"},
            "The two did not read the same documents, so one of them could know more. "
            "It does not count.",
        ),
    ],
)
@pytest.mark.parametrize("model_first", [False, True])
def test_one_model_that_could_know_more_does_not_count(
    changes: dict[str, Any], note: str, model_first: bool
) -> None:
    """Nor one that could know less: that would flatter our agents."""
    alone = locked(1 if model_first else 3, 0.9, one_model="a:b", **changes)
    forecasts = sorted([locked(2, 0.62), alone], key=lambda f: f.id)
    said = compared(*forecasts, close="101")
    saying = said.sayings[Voice.ONE_MODEL]
    assert (saying.chance, saying.counts, said.closest) == (Decimal("0.9"), False, [])
    assert str(saying.note).startswith(note)

    # What nobody knows is not the same either.
    unknown = [replace(f, read=None) for f in (locked(2, 0.62), locked(3, 0.9, one_model="a:b"))]
    assert compared(*unknown).sayings[Voice.ONE_MODEL].counts is False


TEAM_LOCKS = 10


@pytest.mark.parametrize(
    ("before", "after", "place", "can_ask"),
    [
        ([], [], None, True),
        # The first one keeps the place if it can be compared, whoever comes later.
        ([{}], [], 0, False),
        ([{}, {"read": "less"}], [{}, {}], 0, False),
        ([], [{}, {}], 0, False),
        # Before the agents and not comparable: the first one after them, whatever it is.
        ([{"read": "less"}], [], 0, True),
        ([{"bells": -1}, {}], [], 0, True),
        ([{"read": "less"}, {}], [{}, {}], 2, False),
        ([{"read": "less"}], [{"read": "more"}, {}], 1, False),
        ([{"read": "less"}], [{"bells": 1}, {}], 1, False),
        # After the agents there is one try only.
        ([], [{"read": "more"}, {"read": "more"}, {"read": "more"}, {}], 0, False),
        ([], [{"bells": 1}, {}], 0, False),
    ],
)
def test_after_the_agents_there_is_one_try_only(
    before: list[dict[str, Any]], after: list[dict[str, Any]], place: int | None, can_ask: bool
) -> None:
    """Or somebody could ask until one of them looks bad beside our agents."""
    for chances in ((0.9, 0.5, 0.2, 0.1), (0.1, 0.2, 0.5, 0.9)):
        said = iter(chances)
        early = [
            locked(n, next(said), one_model=f"a:{n}", **how) for n, how in enumerate(before, 1)
        ]
        late = [
            locked(n, next(said), one_model=f"a:{n}", **how)
            for n, how in enumerate(after, TEAM_LOCKS + 1)
        ]
        forecasts = [*early, locked(TEAM_LOCKS, 0.6), *late]
        for close in (None, "99", "101"):
            shown = compared(*forecasts, close=close)
            alone = [*early, *late]
            expected = None if place is None else alone[place]
            assert (shown.chosen.one_model, shown.can_ask) == (expected, can_ask)
            assert shown.others == max(0, len(alone) - 1)


@pytest.mark.parametrize("version", ["1:p1", "1:p2", "3:p1"])
def test_a_repeated_answer_after_the_agents_takes_the_place_and_does_not_count(
    version: str,
) -> None:
    """Of the same model, whatever the lineup and the prompts are. If the repeated one were passed
    over, somebody could look at as many as they like and then take another lineup."""
    first = locked(1, 0.9, one_model="a:b", read="less")
    other = locked(2, 0.9, one_model="a:d", read="less")
    again = locked(4, 0.2, version=version, one_model="a:b")
    before = compared(first, other, locked(3, 0.6))
    assert (before.can_ask, before.chosen.answered) == (True, ["a:b", "a:d"])
    said = compared(first, other, locked(3, 0.6), again, locked(5, 0.1, one_model="a:c"))
    assert (said.chosen.one_model, said.can_ask) == (again, False)
    assert said.chosen.answered == ["a:b", "a:d", "a:c"]
    saying = said.sayings[Voice.ONE_MODEL]
    assert (saying.chance, saying.counts) == (Decimal("0.2"), False)
    assert saying.note == (
        "The same model had answered this alone before, and only its first answer can count. "
        "It does not count."
    )


def test_a_model_that_was_asked_something_else_can_have_the_place() -> None:
    other = {"one_model": "a:b", "asked": Asked(("USD",), Decimal(99))}
    # After the agents it is the one try.
    said = compared(locked(1, 0.6), locked(2, 0.9, **other), locked(3, 0.2, one_model="a:c"))
    assert (said.model_status, said.can_ask, said.others) == ("other_question", False, 1)
    # Before them it was none.
    said = compared(locked(1, 0.9, **other), locked(2, 0.6))
    assert (said.model_status, said.can_ask, said.others) == ("other_question", True, 0)
    said = compared(locked(1, 0.9, **other), locked(2, 0.6), locked(3, 0.2, one_model="a:c"))
    assert (said.model_status, said.can_ask, said.others) == ("locked", False, 1)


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
        "note": "No model has answered this alone. It can still be asked. The first answer after "
        "the agents keeps this place. It only counts if it reads the same documents as the agents, "
        "and asked from this page it does.",
        "off_by": None,
        "status": "none",
        "model": None,
        "run_id": None,
        "version": None,
        "locked_at": None,
        "can_ask": True,
        "would_count": True,
        "others": 0,
        "answered": [],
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
    assert (alone["counts"], alone["can_ask"], alone["others"]) == (True, False, 1)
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
    offered = (await get(client, path))["one_model"]
    assert offered["note"].endswith("asked from this page it does.")
    assert offered["would_count"] is True
    # As if a whole session lay between that lock and now. No test can wait for one.
    next_close = NEW_YORK.closing(next(NEW_YORK.sessions_after(LAST_DAY)))
    await move_lock(app, run["id"], next_close + timedelta(minutes=1))
    offered = (await get(client, path))["one_model"]
    assert (offered["can_ask"], offered["would_count"]) == (True, False)
    assert "So its answer would keep this place, be shown and not count" in offered["note"]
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


async def test_a_fake_model_at_work_is_no_answer_to_real_agents(
    client: AsyncClient, app: FastAPI, paid: PaidFake, fake: ScriptedFake
) -> None:
    await client.put("/api/budget", json={"limit_usd": "100"})
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    says(paid, 0.6, 0.6, 0.6)
    await forecast_price(client, app, question["id"], await add_lineup(client, *TEAM, model=PAID))
    meanwhile: list[dict[str, Any]] = []

    async def look() -> None:
        path = f"price-questions/{question['id']}/who-says-what"
        meanwhile.append((await get(client, path))["one_model"])

    fake.answer = lambda _, __: look()
    await forecast_price(client, app, question["id"], await add_lineup(client, "judge"))
    assert [(m["status"], m["can_ask"]) for m in meanwhile] == [("none", True)]


type Runs = Callable[..., Awaitable[dict[str, Any]]]


@pytest.fixture
def run(client: AsyncClient, app: FastAPI, paid: PaidFake) -> Runs:
    """A run about a report on these documents, whose judges say this."""

    async def start(
        event_id: int,
        papers: list[dict[str, Any]],
        *roles: str,
        said: float,
        model: str = PAID,
        twin: bool = False,
    ) -> Any:
        says(paid, *[said] * roles.count("judge"))
        lineup_id = await add_lineup(client, *roles, model=model)
        if twin:
            # The API saves the same agents only once, but it was not always like that.
            async with app.state.sessions.begin() as session:
                query = "INSERT INTO lineups (name) VALUES ('Twin') RETURNING id"
                lineup_id = await session.scalar(text(query))
                query = "INSERT INTO lineup_agents (lineup_id, position, role, model) "
                query += "VALUES (:id, 1, 'judge', :model)"
                await session.execute(text(query), {"id": lineup_id, "model": model})
        body = {"lineup_id": lineup_id, "documents": papers}
        started = await client.post(f"/api/events/{event_id}/runs", json=body)
        assert started.status_code == 202, started.text
        await app.state.runner.wait(started.json()["id"])
        return await get(client, f"runs/{started.json()['id']}")

    return start


A, B = document(title="A", text="One."), document(title="B", text="Two.")
LONG_AGO = (datetime.now(UTC) - timedelta(days=9)).isoformat()


@pytest.mark.parametrize("model_first", [False, True])
@pytest.mark.parametrize(
    ("papers", "same"),
    [
        ([A, B], True),
        ([B, A], True),
        ([A], False),
        ([A, B, document(title="C", text="Guidance raised.")], False),
        ([A, {**B, "text": "Two?"}], False),
        ([A, {**B, "title": "b"}], False),
        ([A, {**B, "url": "https://example.com/other"}], False),
        ([A, {**B, "published_at": LONG_AGO}], False),
    ],
)
async def test_a_model_that_read_something_else_is_shown_and_does_not_count(
    client: AsyncClient,
    app: FastAPI,
    run: Runs,
    model_first: bool,
    papers: list[dict[str, Any]],
    same: bool,
) -> None:
    """Of a report, where no opening of an exchange lies between them. Otherwise yesterday's news
    would look like the skill of whoever came last."""
    await client.put("/api/budget", json={"limit_usd": "100"})
    event_id = await add_event(client)
    if model_first:
        alone = await run(event_id, papers, "judge", said=0.5)
    team = await run(event_id, [A, B], *TEAM, said=0.9)
    if not model_first:
        alone = await run(event_id, papers, "judge", said=0.5)
    await report_is_out(app, event_id)
    await add_result(client, event_id, INDEX_RESULT)

    _, index = await get(client, f"events/{event_id}/who-says-what")
    said = index["one_model"]
    assert (said["run_id"], said["chance"], said["counts"]) == (alone["id"], "0.500000", same)
    assert index["closest"] == (["agents"] if same else [])
    note = "The two did not read the same documents, so one of them could know more. "
    assert said["note"] == (None if same else f"{note}It does not count.")

    topic = {"question": "beats_index"}
    *_, lab = (await get(client, "lab/beside", **topic, version=team["version"]))["beside"]
    assert lab["comparison"]["shared_events"] == int(same)
    assert [(one["reason"], one["events"]) for one in lab["left_out"]] == (
        [] if same else [("different_documents", 1)]
    )
    # The older page of the Lab offers the same pair, and says the same, whoever is first.
    pair = (team["version"], alone["version"])
    for first, second in (pair, pair[::-1]):
        duel = await get(client, "lab/compare", **topic, first=first, second=second)
        assert (duel["comparison"]["shared_events"], duel["different_documents"]) == (
            *(int(same), int(not same)),
        )


async def test_nobody_picks_the_opponent_of_the_agents(
    client: AsyncClient, app: FastAPI, run: Runs
) -> None:
    """Three models were asked with one document more. One of them looked bad, so it is asked again
    with the right ones."""
    await client.put("/api/budget", json={"limit_usd": "100"})
    event_id = await add_event(client)
    team = await run(event_id, [A], *TEAM, said=0.6)
    first, *_ = [
        await run(event_id, [A, B], "judge", said=said, model=f"openrouter:vendor/{name}")
        for said, name in ((0.9, "a"), (0.5, "b"), (0.2, "c"))
    ]
    for wanted in ("before", "after"):
        if wanted == "after":
            await run(event_id, [A], "judge", said=0.2, model="openrouter:vendor/c", twin=True)
        _, index = await get(client, f"events/{event_id}/who-says-what")
        said = index["one_model"]
        assert (said["run_id"], said["counts"], said["can_ask"]) == (first["id"], False, False)
        assert said["others"] == (2 if wanted == "before" else 3)
    await report_is_out(app, event_id)
    await add_result(client, event_id, INDEX_RESULT)
    _, index = await get(client, f"events/{event_id}/who-says-what")
    assert (index["agents"]["run_id"], index["closest"]) == (team["id"], [])


async def test_nobody_picks_the_opponent_by_a_preview_either(
    client: AsyncClient, app: FastAPI, run: Runs
) -> None:
    """Three models were asked before the agents, with one document more. The one that looks worst
    beside them is asked again, as a new lineup and with the right documents."""
    await client.put("/api/budget", json={"limit_usd": "100"})
    event_id = await add_event(client)
    models = [f"openrouter:vendor/{name}" for name in "abc"]
    previews = [
        await run(event_id, [A, B], "judge", said=said, model=model)
        for said, model in zip((0.9, 0.5, 0.2), models, strict=True)
    ]
    team = await run(event_id, [A], *TEAM, said=0.6)
    _, index = await get(client, f"events/{event_id}/who-says-what")
    assert (index["one_model"]["can_ask"], index["one_model"]["answered"]) == (True, models)

    again = await run(event_id, [A], "judge", said=0.2, model=models[-1], twin=True)
    fresh = await run(event_id, [A], "judge", said=0.3, model="openrouter:vendor/d")
    await report_is_out(app, event_id)
    await add_result(client, event_id, INDEX_RESULT)
    _, index = await get(client, f"events/{event_id}/who-says-what")
    said = index["one_model"]
    assert (said["run_id"], said["counts"], said["can_ask"]) == (again["id"], False, False)
    assert said["note"].startswith("The same model had answered this alone before")
    assert (index["closest"], said["others"]) == ([], 4)

    # The Lab says the same about each of them. Only the page has one place.
    topic = {"question": "beats_index"}
    lines = (await get(client, "lab/beside", **topic, version=team["version"]))["beside"]
    beside = {line["other"]["version"]: line for line in lines if line["other"]}
    reasons = [
        *((preview, "different_documents") for preview in previews),
        *((again, "answered_before"), (fresh, None)),
    ]
    assert len(beside) == len(reasons)
    for alone, reason in reasons:
        left_out = beside[alone["version"]]["left_out"]
        assert [one["reason"] for one in left_out] == ([reason] if reason else [])
        pair = {"first": team["version"], "second": alone["version"]}
        duel = await get(client, "lab/compare", **topic, **pair)
        assert duel["comparison"]["shared_events"] == int(reason is None)
        for name in ("answered_before", "different_documents"):
            assert duel[name] == int(reason == name)


async def test_a_model_that_was_too_early_leaves_one_try_after_the_agents(
    client: AsyncClient, app: FastAPI, paid: PaidFake, run: Runs
) -> None:
    await client.put("/api/budget", json={"limit_usd": "100"})
    event_id = await add_event(client)

    async def place() -> dict[str, Any]:
        found: dict[str, Any] = (await get(client, f"events/{event_id}/who-says-what"))[1]
        return found["one_model"] | {"closest": found["closest"]}

    early = await run(event_id, [A], "judge", said=0.2)
    alone = await place()
    # Without agents the place is taken, and nothing can be said about what they will read.
    assert (alone["run_id"], alone["can_ask"], alone["note"]) == (early["id"], False, None)
    await run(event_id, [A, B], *TEAM, said=0.6)
    alone = await place()
    assert (alone["run_id"], alone["counts"], alone["can_ask"]) == (early["id"], False, True)
    assert alone["note"].endswith(
        "It does not count. Another model can still be asked. The first answer after the agents "
        "keeps this place. It only counts if it reads the same documents as the agents, and "
        "asked from this page it does. A model that has answered this alone before cannot count "
        "any more."
    )

    # As soon as somebody asks one, the place is as good as taken.
    meanwhile = []

    async def look() -> str:
        meanwhile.append(await place())
        return json.dumps({"reason": "."} | {key: {"yes": 0.7, "no": 0.3} for key in QUESTIONS})

    paid.answer = lambda _, __: look()
    lineup_id = await add_lineup(client, "judge", model="openrouter:vendor/other")
    body = {"lineup_id": lineup_id, "documents": [A, B]}
    started = (await client.post(f"/api/events/{event_id}/runs", json=body)).json()
    await app.state.runner.wait(started["id"])
    [working] = meanwhile
    assert (working["status"], working["run_id"], working["chance"]) == ("running", None, None)
    assert (working["can_ask"], working["others"]) == (False, 1)
    alone = await place()
    assert (alone["run_id"], alone["counts"], alone["others"]) == (started["id"], True, 1)
    assert (alone["can_ask"], alone["note"]) == (False, None)


async def test_a_model_asked_right_after_the_agents_reads_the_same_stored_documents(
    client: AsyncClient, app: FastAPI
) -> None:
    """And no longer once something new is stored, be it a story or only one share price."""
    company_id = await add_microsoft(client)
    closes = every_day_one_percent(LAST_DAY, 420)
    owner = {"company_id": company_id}
    await store_prices(app, same(closes), **owner)

    async def collect(number: int) -> None:
        news = Document(
            *(str(number), Kind.NEWS, f"Story {number}", f"https://example.com/{number}"),
            *(f"Text {number}.", datetime.now(UTC)),
        )
        assert await store_document(app.state.sessions, company_id, "test", news)

    await collect(1)
    await collect(2)

    async def corrected() -> None:
        # The title and the days stay, and one number is another.
        day = sorted(closes)[-9]
        await store_prices(app, same({day: f"{float(closes[day]) * 1.001:.4f}"}), **owner)

    async def report(number: int) -> str:
        body = {
            "period": f"2027-Q{number}",
            "report_at": (datetime.now(UTC) + timedelta(days=30 * number)).isoformat(),
            **{"eps_basis": "gaap", "currency": "USD"},
        }
        event = await client.post(f"/api/companies/{company_id}/events", json=body)
        assert event.status_code == 201, event.text
        return f"events/{event.json()['id']}"

    async def run(path: str, *roles: str) -> list[str]:
        lineup = {"lineup_id": await add_lineup(client, *roles)}
        started = await client.post(f"/api/{path}/runs", json=lineup)
        assert started.status_code == 202, started.text
        await app.state.runner.wait(started.json()["id"])
        return [document["title"] for document in started.json()["documents"]]

    async def counts(path: str) -> bool:
        found = await get(client, f"{path}/who-says-what")
        [shown] = found if isinstance(found, list) else [found]
        assert shown["one_model"]["status"] == "locked"
        says_so: bool = shown["one_model"]["counts"]
        return says_so

    question = await ask_price(client, company_id, horizon="week")
    prices = f"Closing prices of Microsoft until {LAST_DAY}"
    for path in (f"price-questions/{question['id']}", await report(1)):
        for roles in (TEAM, ("judge",)):
            assert await run(path, *roles) == ["Story 2", "Story 1", prices]
        assert await counts(path) is True

    path = await report(2)
    before = await run(path, *TEAM)
    await corrected()
    assert await run(path, "judge") == before
    assert await counts(path) is False

    path = await report(3)
    await run(path, *TEAM)
    await collect(3)
    assert len(await run(path, "judge")) == 4
    assert await counts(path) is False


async def test_a_model_can_read_what_the_agents_read_whatever_is_stored_since(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    company_id = await add_microsoft(client)
    closes = every_day_one_percent(LAST_DAY, 420)
    await store_prices(app, same(closes), company_id=company_id)
    question = await ask_price(client, company_id, horizon="week")
    event_id, other = await add_event(client, ticker="A"), await add_event(client, ticker="B")
    judge, team = await add_lineup(client, "judge"), await add_lineup(client, *TEAM)

    async def run(path: str, lineup_id: int, status: int = 202, **body: Any) -> dict[str, Any]:
        sent = {"lineup_id": lineup_id, **body}
        started = await client.post(f"/api/{path}/runs", json=sent)
        assert started.status_code == status, started.text
        answer: dict[str, Any] = started.json()
        if status == 202:
            await app.state.runner.wait(answer["id"])
        return answer

    async def read_by(run_id: int) -> list[Any]:
        query = "SELECT name, title, url, published_at, text FROM run_documents "
        async with app.state.sessions() as session:
            rows = await session.execute(text(f"{query} WHERE run_id = {run_id} ORDER BY id"))
            return list(rows.all())

    for path in (f"price-questions/{question['id']}", f"events/{event_id}"):
        # Two that somebody added by hand, so no run finds them among the stored ones.
        first = await run(path, team, documents=[A, B])
        news = Document(
            *(path, Kind.NEWS, "Story", "https://example.com/story"),
            *("Later news.", datetime.now(UTC)),
        )
        assert await store_document(app.state.sessions, company_id, "test", news)
        alone = await run(path, judge, documents_of_run=first["id"])
        assert await read_by(alone["id"]) == await read_by(first["id"])
        found = await get(client, f"{path}/who-says-what")
        assert (found[1] if isinstance(found, list) else found)["one_model"]["counts"] is True

        # What it costs is worked out from the same documents.
        agents = [{"role": "judge", "model": "fake:steady"}]
        if path.startswith("price"):
            body: dict[str, Any] = {"agents": agents, "documents_of_run": first["id"]}
            sizes = await client.post(f"/api/{path}/estimate", json=body)
            assert len(await read_by(first["id"])) == 3  # With the past share prices.
        else:
            draft = {"event_id": event_id, "lineup": {"name": "One", "agents": agents}}
            body = {"message": "", "draft": draft, "documents_of_run": first["id"]}
            sizes = await client.post("/api/chat", json=body)
        assert sizes.status_code == 200, sizes.text
        assert sizes.json()["reading"] is None
        both = {**body, "documents": [{"text_bytes": 9000}]}
        at = "chat" if "draft" in body else f"{path}/estimate"
        assert (await client.post(f"/api/{at}", json=both)).status_code == 422
        said = f"The agents get {len(await read_by(first['id']))} documents with "
        assert sizes.json()["estimate"]["assumptions"][0].startswith(said)

    # Documents of one's own are priced as well, also before the question is stored.
    own = {"agents": agents, "documents": [{"text_bytes": 9000, "title_bytes": 5}]}
    for path in (f"price-questions/{question['id']}", f"companies/{company_id}/price-questions"):
        body = own if path.startswith("price") else {**own, "horizon": "month"}
        costs = await client.post(f"/api/{path}/estimate", json=body)
        assert costs.status_code == 200, costs.text
        assert costs.json()["estimate"]["assumptions"][0] == (
            "The agents get 1 document with about 3 pages of text, and the past share prices of "
            "the company."
        )

    await report_is_out(app, event_id)
    await add_result(client, event_id, INDEX_RESULT)
    topic = {"question": "beats_index"}
    pair = {"first": first["version"], "second": alone["version"]}
    *_, lab = (await get(client, "lab/beside", **topic, version=first["version"]))["beside"]
    duel = await get(client, "lab/compare", **topic, **pair)
    assert lab["comparison"]["shared_events"] == duel["comparison"]["shared_events"] == 1
    assert (lab["left_out"], duel["different_documents"]) == ([], 0)

    # Only of a run that is about the same and has locked, and never beside others.
    path = f"events/{other}"
    fake.answer = lambda _, __: "{}"
    failed = await run(path, team, documents=[A])
    for run_id in (first["id"], failed["id"], 999):
        await run(path, judge, 409, documents_of_run=run_id)
    await run(path, judge, 422, documents_of_run=failed["id"], documents=[A])


async def test_a_model_alone_that_locked_too_late_is_not_passed_over(
    client: AsyncClient, app: FastAPI
) -> None:
    """The report turned out to be earlier, between the locks of the agents and of the model."""
    event_id = await add_event(client)
    for roles in (TEAM, ("judge",)):
        body = {"lineup_id": await add_lineup(client, *roles), "documents": [A]}
        run = (await client.post(f"/api/events/{event_id}/runs", json=body)).json()
        await app.state.runner.wait(run["id"])
    [locked, _] = (await get(client, f"runs/{run['id']}"))["forecasts"]
    async with app.state.sessions.begin() as session:
        at = {"at": datetime.fromisoformat(locked["locked_at"]), "id": event_id}
        await session.execute(text("UPDATE earnings_events SET report_at = :at WHERE id = :id"), at)
    for said in await get(client, f"events/{event_id}/who-says-what"):
        assert said["agents"]["chance"] is not None
        assert (said["one_model"]["status"], said["one_model"]["note"]) == (
            "none",
            "One model has answered this alone, but it locked too late to count. "
            "Now it is too late to ask.",
        )


@pytest.mark.parametrize("disputed", ["agents", "one_model"])
def test_a_disputed_forecast_keeps_its_place_and_does_not_count(disputed: str) -> None:
    waits = {"time_disputed": True}
    ours = locked(1, 0.62, **(waits if disputed == "agents" else {}))
    alone = locked(2, 0.7, one_model="a:b", **(waits if disputed == "one_model" else {}))
    # Neither a later team nor a later model takes the place, whatever the owner decides.
    rest = [locked(3, 0.1), locked(4, 0.1, one_model="a:c")]
    said = compared(ours, alone, *rest, market=saved("0.55"), close="101")
    assert (said.chosen.agents, said.chosen.one_model) == (ours, alone)
    agents, polymarket, model = (said.sayings[voice] for voice in Voice)
    own = agents if disputed == "agents" else model
    assert (own.counts, own.note) == (
        False,
        "It locked after an earlier report time that the source now names, so it does not count "
        "until you decide.",
    )
    if disputed == "one_model":
        assert (agents.counts, polymarket.counts, said.closest) == (True, True, ["agents"])
        assert said.text == "The agents were closer than Polymarket."
        return
    assert (said.answer, said.closest) == (None, [])
    for other in (polymarket, model):
        assert (other.counts, other.note) == (
            False,
            "The forecast that it stands beside does not count, so this one does not either.",
        )
    assert said.text == (
        "The agents are 7 points more confident than Polymarket. "
        "The forecast of the agents does not count."
    )


@pytest.mark.parametrize("team_first", [False, True])
async def test_a_lock_after_the_report_time_of_the_source_counts_nowhere(
    client: AsyncClient, app: FastAPI, run: Runs, team_first: bool
) -> None:
    """The source names a time between the two locks, so only the later one could know."""
    await client.put("/api/budget", json={"limit_usd": "100"})
    page = Page(client, app, await add_event(client))
    days = [datetime.now(BERLIN).replace(hour=12) - timedelta(days=n) for n in (6, 5, 3)]
    early, source_day, late = days
    team = await run(page.event_id, [A], *TEAM, said=0.9)
    alone = await run(page.event_id, [A], "judge", said=0.5)
    await move_lock(app, team["id"], early if team_first else late)
    await move_lock(app, alone["id"], late if team_first else early)
    await page.move(datetime.now(UTC) - timedelta(days=2))
    await add_result(client, page.event_id, INDEX_RESULT)
    who = f"events/{page.event_id}/who-says-what"
    _, index = await get(client, who)
    assert index["closest"] == ["agents"]

    await page.source_says(source_day.date())
    _, index = await get(client, who)
    late_one = "one_model" if team_first else "agents"
    assert index["closest"] == []
    assert (index["agents"]["run_id"], index["one_model"]["run_id"]) == (team["id"], alone["id"])
    assert index[late_one]["counts"] is False
    assert index[late_one]["note"].startswith("It locked after an earlier report time")
    assert index["agents"]["counts"] is team_first
    assert index["one_model"]["counts"] is False

    topic = {"question": "beats_index"}
    lab = await get(client, "lab/beside", **topic, version=team["version"])
    assert lab["version"]["events"] == int(team_first)
    *_, line = lab["beside"]
    assert (line["comparison"]["shared_events"], line["mean_errors"]) == (0, None)
    reasons = [one["reason"] for one in line["left_out"]]
    assert reasons == (["no_forecast"] if team_first else [])
    pair = {"first": team["version"], "second": alone["version"]}
    assert (await get(client, "lab/compare", **topic, **pair))["comparison"]["shared_events"] == 0
