"""What the wrong calls have in common, what the owner decides, and that no run ever hears of it."""

import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from stockme.config import Settings
from stockme.main import create_app
from tests.helpers import CORRECTION, EPS_RESULT, ScriptedFake, add_event, add_result, start_run
from tests.look_back_helpers import (
    FAKE,
    IDEA,
    PAID,
    Priced,
    answering,
    explained,
    look_back,
    scored,
)
from tests.test_market_prices import APP, imported, reached_from

NO = 0.3
JUDGES = {**IDEA, "agent": "judge"}


@pytest.fixture
def paid() -> Priced:
    return Priced()


@pytest.fixture
async def app(settings: Settings, fake: ScriptedFake, paid: Priced) -> AsyncIterator[FastAPI]:
    app = create_app(settings, {"fake": fake, "openrouter": paid})
    async with app.router.lifespan_context(app):
        yield app


async def in_common(client: AsyncClient) -> dict[str, Any]:
    response = await client.get("/api/looking-back/in-common")
    assert response.status_code == 200, response.text
    shown: dict[str, Any] = response.json()
    return shown


async def test_causes_are_counted_and_ideas_stand_under_them(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    nothing = {"wrong_calls": 0, "is_enough": False, "causes": [], "kept": []}
    assert await in_common(client) == {"enough": 5, "real": nothing, "made_up": nothing}

    causes = ["overlooked", "too_sure", "overlooked", "not_knowable", "overlooked"]
    runs = []
    for number, cause in enumerate(causes):
        ideas = [JUDGES] if cause == "overlooked" else []
        fake.answer = answering(NO, explained(cause, ideas=ideas))
        runs.append(await scored(client, app, ticker=f"E{number}"))
        assert (await in_common(client))["made_up"]["wrong_calls"] == number
        await look_back(client, app, runs[-1])
    # A right call has nothing to do here.
    fake.answer = answering(0.7, explained("arguments_held"))
    await look_back(client, app, await scored(client, app, ticker="R"))

    shown = (await in_common(client))["made_up"]
    assert (shown["wrong_calls"], shown["is_enough"]) == (5, True)
    assert [(one["cause"], len(one["calls"])) for one in shown["causes"]] == [
        ("overlooked", 3),
        ("not_knowable", 1),
        ("too_sure", 1),
    ]
    first = shown["causes"][0]
    assert first["text"] == "It was in the documents, and no agent mentioned it"
    assert [call["ticker"] for call in first["calls"]] == ["E4", "E2", "E0"]
    call = first["calls"][0]
    assert (call["subject_id"], call["run_id"]) == (runs[4]["event_id"], runs[4]["id"])
    assert (call["about"], call["chance"], call["idea"]["agent"]) == (
        "2027-Q1",
        "0.300000",
        "judge",
    )

    # Asked again, only the newest answer counts. A corrected result takes the call away.
    fake.answer = answering(NO, explained("weighed_wrongly"))
    await look_back(client, app, runs[4], "fake:other")
    await add_result(client, runs[0]["event_id"], {**EPS_RESULT, "reported_eps": "1", **CORRECTION})
    shown = (await in_common(client))["made_up"]
    assert (shown["wrong_calls"], shown["is_enough"]) == (4, False)
    assert [(one["cause"], len(one["calls"])) for one in shown["causes"]] == [
        ("not_knowable", 1),
        ("overlooked", 1),
        ("weighed_wrongly", 1),
        ("too_sure", 1),
    ]


async def test_what_is_made_up_stays_apart(client: AsyncClient, app: FastAPI, paid: Priced) -> None:
    await client.put("/api/budget", json={"limit_usd": "50"})
    paid.answer = answering(NO, explained("too_sure"))
    run = await scored(client, app, model=PAID)

    async def counts() -> tuple[int, int]:
        shown = await in_common(client)
        return shown["real"]["wrong_calls"], shown["made_up"]["wrong_calls"]

    await look_back(client, app, run, FAKE)
    assert await counts() == (0, 1)
    await look_back(client, app, run, PAID)
    assert await counts() == (1, 0)
    # Trying a fake model later does not take the place of a real answer.
    after = await look_back(client, app, run, FAKE)
    assert (after["newest"]["model"], len(after["earlier"])) == (PAID, 2)
    assert await counts() == (1, 0)


async def test_an_idea_is_sorted_and_the_decision_can_be_undone(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    fake.answer = answering(NO, explained(ideas=[JUDGES]))
    shown = (await look_back(client, app, await scored(client, app)))["newest"]
    path = f"/api/looking-back/ideas/{shown['id']}"

    async def listed() -> str:
        [cause] = (await in_common(client))["made_up"]["causes"]
        decision: str = cause["calls"][0]["idea"]["decision"]
        return decision

    assert await listed() == "undecided"
    for decision in ("worth_testing", "undecided", "dropped", "undecided"):
        response = await client.put(path, json={"decision": decision})
        assert response.json() == {**JUDGES, "decision": decision}
        assert await listed() == decision
    assert (await client.put(path, json={"decision": "done"})).status_code == 422

    fake.answer = answering(NO, explained())
    none = (await look_back(client, app, await scored(client, app, ticker="B")))["newest"]
    for number in (none["id"], 999):
        answer = await client.put(f"/api/looking-back/ideas/{number}", json={"decision": "dropped"})
        assert answer.status_code == 404


async def test_only_a_decided_idea_outlives_its_answer(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    async def kept() -> list[tuple[int, str]]:
        ideas = [call["idea"] for call in (await in_common(client))["made_up"]["kept"]]
        return [(idea["look_back_id"], idea["decision"]) for idea in ideas]

    async def decide(number: int, decision: str) -> None:
        path = f"/api/looking-back/ideas/{number}"
        assert (await client.put(path, json={"decision": decision})).status_code == 200

    fake.answer = answering(NO, explained(ideas=[JUDGES]))
    run = await scored(client, app)
    first = (await look_back(client, app, run))["newest"]["id"]
    await decide(first, "worth_testing")
    assert await kept() == []  # It stands under its cause.
    second = (await look_back(client, app, run))["newest"]["id"]
    assert await kept() == [(first, "worth_testing")]
    third = (await look_back(client, app, run))["newest"]["id"]
    await decide(second, "dropped")
    found = (await in_common(client))["made_up"]
    assert (found["wrong_calls"], len(found["causes"][0]["calls"])) == (1, 1)
    assert found["causes"][0]["calls"][0]["idea"]["look_back_id"] == third
    assert await kept() == [(second, "dropped"), (first, "worth_testing")]
    await decide(first, "undecided")
    assert await kept() == [(second, "dropped")]

    # A corrected result can turn the call around. What was decided stays all the same.
    right = {**EPS_RESULT, "reported_eps": "1", **CORRECTION}
    await add_result(client, run["event_id"], right)
    assert (await in_common(client))["made_up"]["wrong_calls"] == 0
    assert await kept() == [(second, "dropped")]


async def test_nothing_it_writes_reaches_an_agent_of_a_run(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    """The next run about the same company, asked with the stored documents and in the chat."""
    secret = "Zanzibar"
    idea = {"change": f"{secret} change", "agent": "judge", "effect": f"{secret} effect"}
    points = [{"text": f"{secret} point", "source": "C1"}]
    fake.answer = answering(
        NO, explained(explanation=f"{secret} decided it.", points=points, ideas=[idea])
    )
    run = await scored(client, app)
    shown = (await look_back(client, app, run))["newest"]
    assert secret in json.dumps(shown)
    await client.put(f"/api/looking-back/ideas/{shown['id']}", json={"decision": "worth_testing"})
    asked = len(fake.prompts)

    company_id = (await client.get("/api/companies")).json()[0]["id"]
    body = {
        "period": "2027-Q2",
        "report_at": "2027-06-01T12:00:00Z",
        "eps_estimate": "1.5",
        "eps_basis": "ifrs",
        "currency": "EUR",
    }
    event = await client.post(f"/api/companies/{company_id}/events", json=body)
    await app.state.runner.wait(
        (await start_run(client, event.json()["id"], "news", "bull", "judge"))["id"]
    )
    later = fake.prompts[asked:]
    assert len(later) == 3
    for prompt in later:
        assert secret not in prompt.user + prompt.system
    chat = await client.post("/api/chat", json={"message": "Example AG 2027-Q2 with 3 judges"})
    assert chat.status_code == 200
    assert secret not in chat.text


def test_no_code_that_forecasts_leads_to_it() -> None:
    """Only its costs count beside those of the runs, in monthly.py. The chat asks that file."""
    package = APP / "looking_back"
    shapes = APP / "api" / "schemas.py"
    reached = reached_from(
        "forecasting", "sources", "questions", "providers", "chat", "markets", not_through=shapes
    )
    assert APP / "forecasting" / "monthly.py" in reached
    assert [path for path in reached if package in path.parents] == []

    tables = {"LookBack", "LookBackCall", "LookBackStatus", "LookBackSwitch", "DecidedIdea"}
    for path in reached - {shapes}:
        used = tables & set(imported(path).get(APP / "models.py", ()))
        if path == APP / "forecasting" / "monthly.py":
            assert used == {"LookBack", "LookBackCall", "LookBackStatus"}
            # What it costs and whether it is open, never a word of it.
            for word in ("explanation", "idea_", "cause", "points", "output"):
                assert word not in path.read_text()
        else:
            assert used == set(), path
        assert "look_back" not in path.read_text() or path.name in ("models.py", "monthly.py")


async def test_the_page_about_an_event_without_forecasts(client: AsyncClient) -> None:
    event_id = await add_event(client)
    assert (await client.get(f"/api/looking-back/subjects/{event_id}")).json() == []
