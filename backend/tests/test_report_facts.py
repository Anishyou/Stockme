"""What the Report page shows is what the Lab counts. Nothing is left to the page."""

import asyncio
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text

from stockme.providers import ProviderError
from tests.helpers import (
    COPY_RUN,
    CORRECTION,
    EPS_RESULT,
    INDEX_RESULT,
    ScriptedFake,
    add_event,
    add_lineup,
    add_result,
    document,
    is_judge,
    report_is_out,
    verdict,
)

QUESTIONS = ["eps_beat", "beats_index"]


class Desk:
    """Events of their own companies and runs on them, with a judge who says what it is told."""

    def __init__(self, client: AsyncClient, app: FastAPI, fake: ScriptedFake) -> None:
        self.client, self.app = client, app
        self.chance = 0.8
        self.events = 0
        fake.answer = lambda _, __: verdict(self.chance, 1 - self.chance)

    async def event(self, **changes: Any) -> int:
        self.events += 1
        return await add_event(self.client, ticker=f"C{self.events}", **changes)

    async def run(self, event_id: int, lineup_id: int, chance: float = 0.8) -> int:
        self.chance = chance
        body = {"lineup_id": lineup_id, "documents": [document()]}
        started = await self.client.post(f"/api/events/{event_id}/runs", json=body)
        run_id: int = started.json()["id"]
        await self.app.state.runner.wait(run_id)
        return run_id

    async def show(self, run_id: int) -> dict[str, Any]:
        shown: dict[str, Any] = (await self.client.get(f"/api/runs/{run_id}")).json()
        return shown

    async def scorings(self, run_id: int) -> list[Any]:
        return [forecast["scoring"] for forecast in (await self.show(run_id))["forecasts"]]

    async def agrees_with_the_lab(self) -> None:
        """Adds up all forecasts as the Report page gets them. The Lab must say the same."""
        runs = []
        for event in (await self.client.get("/api/events")).json():
            listed = (await self.client.get(f"/api/events/{event['id']}/runs")).json()
            own_runs = [await self.show(run["id"]) for run in listed]
            runs += own_runs
            if shown := event["forecast"]:
                about = [
                    f["scoring"]["call"]
                    for run in own_runs
                    for f in run["forecasts"]
                    if (f["question"], f["median"]) == (shown["question"], shown["median"])
                ]
                assert shown["call"] in about
        for question in QUESTIONS:
            board = await self.client.get("/api/lab/scoreboard", params={"question": question})
            for row in board.json()["versions"]:
                own = [
                    forecast
                    for run in runs
                    if run["version"] == row["version"]
                    for forecast in run["forecasts"]
                    if forecast["question"] == question
                ]
                reasons = Counter(f["scoring"]["not_scored_because"] for f in own)
                assert reasons.pop(None, 0) == row["events"]
                assert reasons == {why: n for why, n in row["left_out"].items() if n}
                errors = [
                    (float(f["median"]) - f["scoring"]["answer"]) ** 2
                    for f in own
                    if f["scoring"]["answer"] is not None
                ]
                if errors:
                    mean = sum(errors) / len(errors)
                    assert row["mean_brier"]["median"] == pytest.approx(mean)


@pytest.fixture
def desk(client: AsyncClient, app: FastAPI, fake: ScriptedFake) -> Desk:
    return Desk(client, app, fake)


def scored(answer: bool, call: str) -> dict[str, Any]:
    return {"answer": answer, "call": call, "not_scored_because": None}


def left_out(reason: str) -> dict[str, Any]:
    return {"answer": None, "call": None, "not_scored_because": reason}


async def test_every_forecast_says_what_the_lab_says(
    client: AsyncClient, app: FastAPI, desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    lineup, other = [await add_lineup(client, "judge", model=f"fake:{n}") for n in "ab"]
    beat, edge, ahead, overdue, late, basis, currency, moved = [
        await desk.event(**changes)
        for changes in (*[{}] * 5, {"eps_basis": "adjusted"}, {"currency": "USD"}, {})
    ]
    right = await desk.run(beat, lineup, 0.8)
    repeated = await desk.run(beat, lineup, 0.1)
    wrong = await desk.run(beat, other, 0.1)
    half = await desk.run(edge, lineup, 0.5)
    first = {name: await desk.run(name, lineup) for name in (ahead, overdue, late, basis, currency)}
    late_again = await desk.run(late, lineup)
    about_dax = await desk.run(moved, lineup)
    monkeypatch.setattr("stockme.api.starting.PROMPT_VERSION", "2")
    new_prompts = await desk.run(beat, lineup, 0.3)
    assert await desk.scorings(right) == [left_out("not_reported_yet")] * 2
    await desk.agrees_with_the_lab()

    for event_id in (beat, edge, overdue, late, basis, currency, moved):
        await report_is_out(app, event_id, timedelta(days=event_id == late))
    async with app.state.sessions.begin() as session:
        moving = "UPDATE companies SET country = 'US' FROM earnings_events e WHERE e.id = :id"
        await session.execute(text(f"{moving} AND company_id = companies.id"), {"id": moved})
    for event_id in (beat, late, basis, currency, moved):
        await add_result(client, event_id, EPS_RESULT)
        await add_result(client, event_id, INDEX_RESULT)
    await add_result(client, edge, {**EPS_RESULT, "reported_eps": "1.45"})
    # The estimate of the event does not matter any more, only that of the forecast.
    await client.patch(f"/api/events/{beat}", json={"eps_estimate": "9.99"})

    assert await desk.scorings(right) == [scored(True, "right")] * 2
    assert await desk.scorings(wrong) == [scored(True, "wrong")] * 2
    assert await desk.scorings(new_prompts) == [scored(True, "wrong")] * 2
    assert await desk.scorings(repeated) == [left_out("not_first_run")] * 2
    assert await desk.scorings(half) == [scored(False, "no_call"), left_out("result_missing")]
    assert await desk.scorings(first[ahead]) == [left_out("not_reported_yet")] * 2
    assert await desk.scorings(first[overdue]) == [left_out("result_missing")] * 2
    assert await desk.scorings(first[late]) == [left_out("locked_late")] * 2
    assert await desk.scorings(late_again) == [left_out("not_first_run")] * 2
    for event_id in (basis, currency):
        expected = [left_out("does_not_match"), scored(True, "right")]
        assert await desk.scorings(first[event_id]) == expected
    assert await desk.scorings(about_dax) == [scored(True, "right"), left_out("does_not_match")]
    await desk.agrees_with_the_lab()

    # Exactly the estimate, and exactly like the index, is a no.
    await add_result(client, beat, {**EPS_RESULT, "reported_eps": "1.45", **CORRECTION})
    equal = {"share_change_pct": "-0.4", "index_change_pct": "-0.4"}
    await add_result(client, beat, {**INDEX_RESULT, **equal, **CORRECTION})
    assert await desk.scorings(right) == [scored(False, "wrong")] * 2
    assert await desk.scorings(wrong) == [scored(False, "right")] * 2
    assert await desk.scorings(repeated) == [left_out("not_first_run")] * 2
    await add_result(
        client, beat, {**EPS_RESULT, "eps_basis": "gaap", "reason": "Basis", "corrects": 2}
    )
    assert await desk.scorings(right) == [left_out("does_not_match"), scored(False, "wrong")]
    await desk.agrees_with_the_lab()


async def test_a_run_can_be_the_first_for_one_question_only(
    client: AsyncClient, app: FastAPI, desk: Desk
) -> None:
    lineup = await add_lineup(client, "judge")
    event_id = await desk.event(eps_estimate=None)
    index_only = await desk.run(event_id, lineup)
    await client.patch(f"/api/events/{event_id}", json={"eps_estimate": "1.45"})
    both, third = [await desk.run(event_id, lineup) for _ in range(2)]
    other = await desk.run(event_id, await add_lineup(client, "judge", model="fake:b"))

    url = f"/api/events/{event_id}/runs"
    listed = {run["id"]: run for run in (await client.get(url)).json()}
    assert {run_id: run["counts_for"] for run_id, run in listed.items()} == {
        index_only: ["beats_index"],
        both: ["eps_beat"],
        third: [],
        other: QUESTIONS,
    }
    # Also if the first ones are on another page.
    page = (await client.get(url, params={"limit": 2})).json()
    assert page == [listed[other], listed[third]]

    await report_is_out(app, event_id)
    await add_result(client, event_id, EPS_RESULT)
    await add_result(client, event_id, INDEX_RESULT)
    assert await desk.scorings(index_only) == [scored(True, "right")]
    assert await desk.scorings(both) == [scored(True, "right"), left_out("not_first_run")]
    await desk.agrees_with_the_lab()


async def test_runs_and_forecasts_name_what_they_belong_to(
    client: AsyncClient, app: FastAPI, desk: Desk
) -> None:
    lineup = await add_lineup(client, "judge")
    event_id = await desk.event()
    run = await desk.show(await desk.run(event_id, lineup))
    assert (run["version"], run["prompt_version"]) == (f"{lineup}:1", "1")
    async with app.state.sessions.begin() as session:
        await session.execute(text("UPDATE companies SET country = 'US'"))
        old = await session.scalar(text(COPY_RUN))  # From before versions were kept.
    # The one of the forecast, wherever the company is now.
    again = await desk.show(run["id"])
    assert [forecast["index_name"] for forecast in again["forecasts"]] == ["DAX", "DAX"]

    listed = (await client.get(f"/api/events/{event_id}/runs")).json()
    facts = {
        r["id"]: (r["version"], r["prompt_version"], r["locked_at"], r["counts_for"])
        for r in listed
    }
    locked_at = min(forecast["locked_at"] for forecast in run["forecasts"])
    assert facts == {
        run["id"]: (f"{lineup}:1", "1", locked_at, QUESTIONS),
        old: (None, None, None, []),
    }
    assert (await desk.show(old))["version"] is None

    moved = await desk.show(await desk.run(event_id, lineup))
    assert {forecast["index_name"] for forecast in moved["forecasts"]} == {"S&P 500"}


async def test_a_working_run_asks_no_extra_questions(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake, queries: list[str]
) -> None:
    asked, go = asyncio.Event(), asyncio.Event()

    async def wait() -> None:
        asked.set()
        await go.wait()

    fake.answer = lambda _, __: wait()
    event_id = await add_event(client)
    lineup = await add_lineup(client, "judge")
    body = {"lineup_id": lineup, "documents": [document()]}
    run_id = (await client.post(f"/api/events/{event_id}/runs", json=body)).json()["id"]
    await asked.wait()

    def about_scoring() -> int:
        return sum("FROM results" in q or "ORDER BY forecasts.locked_at" in q for q in queries)

    queries.clear()
    working = (await client.get(f"/api/runs/{run_id}")).json()
    assert (working["status"], working["forecasts"]) == ("running", [])
    assert about_scoring() == 0
    before = len(queries)

    go.set()
    await app.state.runner.wait(run_id)
    queries.clear()
    done = (await client.get(f"/api/runs/{run_id}")).json()
    assert len(done["forecasts"]) == 2
    assert about_scoring() == 2
    assert len(queries) == before + 3  # The votes are the third.


async def test_the_list_says_where_each_event_stands_in_three_queries(
    client: AsyncClient, app: FastAPI, desk: Desk, fake: ScriptedFake, queries: list[str]
) -> None:
    lineup = await add_lineup(client, "judge")
    new, failed, running, locked, again = [await desk.event() for _ in range(5)]
    missing, unforecast, half, corrected, complete = [await desk.event() for _ in range(5)]
    for event_id in (locked, again, missing, complete):
        await desk.run(event_id, lineup)
    async with app.state.sessions.begin() as session:
        for event_id in (running, again, missing):  # Open runs. The last one is overdue.
            await session.execute(text(COPY_RUN.replace("SELECT event_id", f"SELECT {event_id}")))
    fake.answer = lambda _, __: "{}"
    await desk.run(failed, lineup)
    for event_id in (missing, unforecast, half, corrected, complete):
        await report_is_out(app, event_id)
    await add_result(client, half, INDEX_RESULT)
    for body in (EPS_RESULT, {**EPS_RESULT, **CORRECTION}):  # Two rows, but one question.
        await add_result(client, corrected, body)
    for body in (EPS_RESULT, INDEX_RESULT):
        await add_result(client, complete, body)

    queries.clear()
    listed = (await client.get("/api/events")).json()
    # However many there are: the events, their forecasts and their results.
    assert len(queries) == 3
    assert {event["id"]: event["state"] for event in listed} == {
        new: "no_forecast",
        failed: "no_forecast",
        running: "running",
        locked: "locked",
        again: "locked",
        missing: "result_missing",
        unforecast: "result_missing",
        half: "result_incomplete",
        corrected: "result_incomplete",
        complete: "result_recorded",
    }
    forecast = {locked, again, missing, complete}
    calls = {event["id"]: event["forecast"] and event["forecast"]["call"] for event in listed}
    assert calls[complete] == "right"  # The estimate was beaten.
    assert not any(call for number, call in calls.items() if number != complete)
    for event in listed:
        alone = (await client.get(f"/api/events/{event['id']}")).json()
        # Only the list has the forecast, because the page loads the runs themselves.
        assert (event.pop("forecast") is None) == (event["id"] not in forecast)
        assert alone == {**event, "earlier_report": None, "time_decision": None}


async def test_an_event_that_is_not_there(client: AsyncClient) -> None:
    assert (await client.get("/api/events/999")).status_code == 404
    assert (await client.get("/api/events/99999999999")).status_code == 422


async def test_the_leaderboard_says_what_judging_an_event_costs(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    async def board() -> list[tuple[str, str | None, int]]:
        shown = await client.get("/api/lab/leaderboard", params={"question": "eps_beat"})
        entries = shown.json()["entries"]
        return [(e["model"], e["cost_per_event_usd"], e["cost_unclear"]) for e in entries]

    async def run(event_id: int, lineup_id: int, *judges: Any) -> None:
        """Each call of a judge costs what is given, or fails in that way."""
        steps = iter(judges)

        def answer(prompt: Any, _: int) -> str | None:
            fake.cost = Decimal("0.05")
            if not is_judge(prompt):
                return None
            step = next(steps)
            if isinstance(step, ProviderError):
                raise step
            text, fake.cost = step
            return str(text)

        fake.answer = answer
        body = {"lineup_id": lineup_id, "documents": [document()]}
        started = await client.post(f"/api/events/{event_id}/runs", json=body)
        await app.state.runner.wait(started.json()["id"])

    app.state.runner.tools = replace(app.state.runner.tools, pauses=(0.0,))
    fake.highest = Decimal("0.10")
    good, bad = verdict(0.8, 0.2), "{}"
    lineup = await add_lineup(client, "news", "bull", "judge")
    first, second = [await add_event(client, ticker=ticker) for ticker in "AB"]
    assert await board() == []
    await run(first, lineup, (good, Decimal("0.01")))
    await run(first, lineup, (good, Decimal("0.09")))  # Repeated.
    await run(second, lineup, (bad, Decimal("0.07")), (bad, Decimal("0.07")))  # Failed.
    # An answer that had to be asked for twice cost both calls.
    await run(second, lineup, (bad, Decimal("0.02")), (good, Decimal("0.03")))
    await report_is_out(app, first)
    await report_is_out(app, second)
    assert await board() == []
    await add_result(client, first, EPS_RESULT)
    assert await board() == [("fake:steady", "0.01000000", 0)]
    await add_result(client, second, EPS_RESULT)
    assert await board() == [("fake:steady", "0.03000000", 0)]

    # A call that broke off may have cost anything up to its limit, so it is only counted.
    third = await add_event(client, ticker="C")
    broken = ProviderError("Broke off", cost_usd=None, retry=True)
    await run(third, lineup, broken, (good, Decimal("0.01")))
    await report_is_out(app, third)
    await add_result(client, third, EPS_RESULT)
    assert await board() == [("fake:steady", "0.03000000", 1)]
