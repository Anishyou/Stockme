import asyncio
import hashlib
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import URL, text

from stockme.config import Settings
from stockme.forecasting.calls import finish
from stockme.forecasting.combine import combine, reconcile
from stockme.main import create_app
from stockme.providers import Prompt, ProviderError
from tests.conftest import run_on_server
from tests.helpers import (
    ALL_ROLES,
    CLAIMS,
    COPY_RUN,
    ScriptedFake,
    add_event,
    add_lineup,
    document,
    is_judge,
    start_run,
    verdict,
)

OPEN = "SELECT count(*) FROM agent_calls WHERE cost_usd IS NULL"


@pytest.fixture(autouse=True)
def quick_retries(app: FastAPI) -> None:
    app.state.runner.tools = replace(app.state.runner.tools, pauses=(0.0, 0.0))


async def finished(client: AsyncClient, app: FastAPI, run: dict[str, Any]) -> dict[str, Any]:
    await asyncio.wait_for(app.state.runner.wait(run["id"]), 20)
    shown: dict[str, Any] = (await client.get(f"/api/runs/{run['id']}")).json()
    assert shown["status"] != "running"
    assert Decimal(shown["reserved_usd"]) == 0
    assert {a["state"] for a in shown["agents"]} <= {"done", "failed", "stopped"}
    if shown["status"] != "done":
        assert shown["forecasts"] == []
    return shown


async def in_flight(fake: ScriptedFake, count: int) -> None:
    async with asyncio.timeout(10):
        while fake.active < count:  # noqa: ASYNC110  (polling is enough for a test)
            await asyncio.sleep(0.005)


def wait_for_each_other(count: int) -> Callable[[Prompt, int], Any]:
    """The first calls only go on when that many are under way at the same time."""
    barrier = asyncio.Barrier(count)

    async def meet(number: int) -> None:
        if number <= count:
            await barrier.wait()

    return lambda _, number: meet(number)


async def query(app: FastAPI, statement: str) -> Any:
    async with app.state.sessions() as session:
        return await session.scalar(text(statement))


async def test_from_request_to_locked_forecast(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    fake.answer = lambda prompt, number: (
        verdict(0.5 + number / 100, 0.3) if is_judge(prompt) else None
    )
    run = await start_run(client, await add_event(client), *ALL_ROLES)
    assert run["status"] == "running"
    assert run["forecasts"] == []

    run = await finished(client, app, run)
    assert (run["status"], run["error"]) == ("done", None)
    assert [a["state"] for a in run["agents"]] == ["done"] * len(ALL_ROLES)
    assert run["agents"][0]["claims"][0]["document"] == run["documents"][0]["name"]
    assert [f["question"] for f in run["forecasts"]] == ["eps_beat", "beats_index"]
    for forecast in run["forecasts"]:
        check_proof(forecast, run)
        assert forecast["locked_in_time"]
        assert len(forecast["votes"]) == 3
        # Anybody can repeat the maths from the votes alone.
        chances = [reconcile(Decimal(v["yes"]), Decimal(v["no"])) for v in forecast["votes"]]
        again = combine(chances)
        assert Decimal(forecast["median"]) == again.median
        assert Decimal(forecast["geometric_mean"]) == again.geometric_mean
        assert Decimal(forecast["mean"]) == again.mean


def check_proof(forecast: dict[str, Any], run: dict[str, Any]) -> None:
    """The digest covers what the API shows, and follows from it."""
    statement = forecast["statement"]
    assert hashlib.sha256(statement.encode()).hexdigest() == forecast["digest"]
    proven = json.loads(statement)
    for name in ("question", "median", "geometric_mean", "mean", "eps_estimate", "currency"):
        assert proven[name] == forecast[name]
    assert datetime.fromisoformat(proven["report_at"]) == datetime.fromisoformat(
        forecast["report_at"]
    )
    assert proven["votes"] == forecast["votes"]
    assert proven["lineup"] == {
        "id": run["lineup_id"],
        "agents": [{k: agent[k] for k in ("position", "role", "model")} for agent in run["agents"]],
    }
    assert len(proven["salt"]) == 64
    canonical = json.dumps(proven, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert canonical == statement


async def test_agents_work_in_order_and_judges_see_no_other_judge(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    def answer(prompt: Prompt, number: int) -> str:
        if is_judge(prompt):
            return verdict(0.6, 0.4).replace("Because.", f"SECRET{number}")
        return CLAIMS.replace("Sales rose.", f"CLAIM{number}.")

    fake.answer = answer
    await finished(client, app, await start_run(client, await add_event(client), *ALL_ROLES))
    analysts, debate, judges = fake.prompts[:3], fake.prompts[3:5], fake.prompts[5:]
    assert all("Sales rose by 4%." in p.user and "CLAIM" not in p.user for p in analysts)
    for prompt in debate:
        assert all(f"CLAIM{n}." in prompt.user for n in (1, 2, 3))
        assert not any(f"CLAIM{n}." in prompt.user for n in (4, 5))
        assert "Sales rose by 4%." not in prompt.user
    for prompt in judges:
        assert all(f"CLAIM{n}." in prompt.user for n in (1, 2, 3, 4, 5))
        assert "SECRET" not in prompt.user


async def test_a_single_judge_reads_the_documents(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    event_id = await add_event(client, eps_estimate=None)
    run = await finished(client, app, await start_run(client, event_id, "judge"))
    assert "Sales rose by 4%." in fake.prompts[0].user
    # Without an estimate there is nothing to beat.
    assert "eps_beat" not in fake.prompts[0].user
    assert [f["question"] for f in run["forecasts"]] == ["beats_index"]


async def test_claims_without_a_known_document_are_dropped(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    claims = [
        {"text": "Real.", "document": "D1"},
        {"text": "Invented.", "document": "D2"},
        {"text": "Vague.", "document": "the internet"},
    ]
    fake.answer = lambda prompt, _: None if is_judge(prompt) else json.dumps({"claims": claims})
    run = await finished(client, app, await start_run(client, await add_event(client), *ALL_ROLES))
    assert run["agents"][0]["claims"] == [{**claims[0], "change": None}]
    assert run["agents"][0]["claims_dropped"] == 2
    assert "Invented." not in fake.prompts[-1].user


async def test_a_bad_answer_is_asked_for_once_more(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    fake.answer = lambda _, number: "I would rather not say\x00." if number == 1 else None
    run = await finished(client, app, await start_run(client, await add_event(client), "judge"))
    assert run["status"] == "done"
    assert run["agents"][0]["calls"] == 2
    first = "SELECT output FROM agent_calls ORDER BY id LIMIT 1"
    assert await query(app, first) == "I would rather not say."


async def test_two_bad_answers_end_the_run(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    fake.answer = lambda _, __: "{}"
    run = await start_run(client, await add_event(client), "news", "judge")
    run = await finished(client, app, run)
    assert run["status"] == "failed"
    assert "Agent 1 (news, fake:steady)" in run["error"]
    assert [(a["state"], a["calls"]) for a in run["agents"]] == [("failed", 2), ("stopped", 0)]


async def test_sixty_judges_keep_to_the_parallel_limit_and_the_budget(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    # Their ceilings add up to 3.00, five times the budget. It is still enough,
    # because each call gives back what it did not use.
    fake.highest, fake.cost, fake.delay = Decimal("0.05"), Decimal("0.01"), 0.01
    fake.answer = wait_for_each_other(8)
    event_id = await add_event(client)
    run = await start_run(client, event_id, *["judge"] * 60, budget_usd="0.64")
    run = await finished(client, app, run)
    assert (run["status"], run["error"]) == ("done", None)
    assert Decimal(run["spent_usd"]) == Decimal("0.60")
    assert len(run["forecasts"][0]["votes"]) == 60
    assert fake.most_active == 8
    assert fake.most_at_risk <= Decimal("0.64")


async def test_sixty_judges_stop_at_the_budget(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    # The worst case: every call costs all that it may.
    fake.highest = fake.cost = Decimal("0.05")
    fake.delay = 0.01
    event_id = await add_event(client)
    run = await start_run(client, event_id, *["judge"] * 60, budget_usd="0.52")
    run = await finished(client, app, run)
    assert run["status"] == "failed"
    assert "limit of $0.52 for this run is reached" in run["error"]
    assert Decimal(run["spent_usd"]) == Decimal("0.50")
    assert fake.most_at_risk <= Decimal("0.52")
    assert len(fake.prompts) == 10


@pytest.mark.parametrize("judges", [1, 8])
async def test_a_call_dearer_than_its_limit_ends_the_run(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake, judges: int
) -> None:
    fake.highest, fake.cost = Decimal("0.02"), Decimal("0.25")
    event_id = await add_event(client)
    run = await start_run(client, event_id, *["judge"] * judges, budget_usd="0.20")
    run = await finished(client, app, run)
    assert run["status"] == "failed"
    assert "more than the limit" in run["error"]


async def test_failed_calls_are_repeated_and_count_in_full(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    def answer(_: Prompt, number: int) -> None:
        if number == 1:
            raise ProviderError("Broke off", cost_usd=None, retry=True)
        if number == 2:
            raise ProviderError("Broke off", cost_usd=Decimal("0.02"), retry=True, wait=0)

    fake.highest, fake.cost, fake.answer = Decimal("0.05"), Decimal("0.01"), answer
    run = await finished(client, app, await start_run(client, await add_event(client), "judge"))
    assert run["status"] == "done"
    assert run["agents"][0]["calls"] == 3
    assert Decimal(run["spent_usd"]) == Decimal("0.08")
    assert await query(app, "SELECT count(*) FROM agent_calls WHERE NOT cost_known") == 1


@pytest.mark.parametrize(
    ("error", "calls"),
    [
        (ProviderError("Is down", cost_usd=Decimal(0), retry=True), 3),
        (ProviderError("Is down", cost_usd=Decimal(0), retry=False), 1),
        (ProviderError("Is down", cost_usd=Decimal(0), retry=True, wait=3600), 1),
    ],
)
async def test_retries_have_an_end(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake, error: ProviderError, calls: int
) -> None:
    def answer(_: Prompt, __: int) -> None:
        raise error

    fake.answer = answer
    run = await finished(client, app, await start_run(client, await add_event(client), "judge"))
    assert run["error"] == "Agent 1 (judge, fake:steady): Is down"
    assert run["agents"][0]["calls"] == calls


async def test_retries_cannot_pass_the_budget(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    def answer(_: Prompt, __: int) -> None:
        raise ProviderError("Broke off", cost_usd=None, retry=True)

    fake.highest, fake.answer = Decimal("0.05"), answer
    run = await start_run(client, await add_event(client), "judge", budget_usd="0.12")
    run = await finished(client, app, run)
    assert "limit of" in run["error"]
    assert Decimal(run["spent_usd"]) == Decimal("0.10")


async def test_a_silent_model_runs_into_the_time_limit(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    app.state.runner.tools = replace(app.state.runner.tools, time_limit=0.02)
    fake.highest, fake.delay = Decimal("0.05"), 60
    run = await finished(client, app, await start_run(client, await add_event(client), "judge"))
    assert "No answer came" in run["error"]
    assert Decimal(run["spent_usd"]) == Decimal("0.15")


async def test_a_silent_price_list_runs_into_the_time_limit(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    app.state.runner.tools = replace(app.state.runner.tools, time_limit=0.02)
    fake.price_delay = 60
    run = await finished(client, app, await start_run(client, await add_event(client), "judge"))
    assert "No price came" in run["error"]
    assert Decimal(run["spent_usd"]) == 0


async def test_all_judges_share_one_copy_of_the_material(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    run = await start_run(client, await add_event(client), "news", "bull", *["judge"] * 10)
    await finished(client, app, run)
    judges = [prompt for prompt in fake.prompts if is_judge(prompt)]
    assert len({id(prompt.user) for prompt in judges}) == 1
    # What one stage has read could be repeated in its claims, so the next stage
    # gets fences with another mark.
    marks = {prompt.user.split("<<<DATA ")[1][:16] for prompt in fake.prompts}
    assert len(marks) == 3


async def test_a_fault_of_our_own_ends_the_run_without_details(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    def answer(_: Prompt, __: int) -> None:
        raise ZeroDivisionError("internal detail")

    fake.answer = answer
    run = await finished(client, app, await start_run(client, await add_event(client), "judge"))
    assert run["status"] == "failed"
    assert "inside the service" in run["error"]
    assert "detail" not in json.dumps(run)


async def test_models_work_without_holding_a_database_connection(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    # The pool has 15 connections. All 40 judges wait for each other, so the run
    # can only end if none of them keeps one meanwhile.
    app.state.runner.tools = replace(app.state.runner.tools, slots=asyncio.Semaphore(40))
    fake.answer = wait_for_each_other(40)
    run = await start_run(client, await add_event(client), *["judge"] * 40)
    assert (await finished(client, app, run))["status"] == "done"
    assert fake.most_active == 40


async def test_cancel(client: AsyncClient, app: FastAPI, fake: ScriptedFake) -> None:
    fake.highest, fake.delay = Decimal("0.05"), 60
    run = await start_run(client, await add_event(client), *["judge"] * 12)
    await in_flight(fake, 8)
    working = (await client.get(f"/api/runs/{run['id']}")).json()
    assert Decimal(working["reserved_usd"]) == Decimal("0.40")
    states = [a["state"] for a in working["agents"]]
    assert (states.count("working"), states.count("waiting")) == (8, 4)

    url = f"/api/runs/{run['id']}/cancel"
    foreign = await client.post(url, headers={"origin": "https://evil.example"})
    assert foreign.status_code == 403
    assert fake.active == 8
    # Twice at once, as by an impatient click.
    first, second = await asyncio.gather(
        client.post(url, headers={"origin": "http://localhost:5173"}),
        client.post(url, headers={"origin": "http://localhost"}),
    )
    assert (first.status_code, second.status_code) == (200, 200)
    assert fake.active == 0
    run = await finished(client, app, run)
    assert run["status"] == "cancelled"
    assert {a["state"] for a in run["agents"]} == {"stopped"}
    # The provider may still charge for the calls that were cut off.
    assert Decimal(run["spent_usd"]) == Decimal("0.40")


async def test_a_write_that_has_begun_survives_a_cancellation() -> None:
    begun, written = asyncio.Event(), []

    async def write() -> None:
        begun.set()
        await asyncio.sleep(0.02)
        written.append("cost")

    task = asyncio.create_task(finish(write()))
    await begun.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert written == ["cost"]


async def test_only_an_open_run_can_be_cancelled(client: AsyncClient, app: FastAPI) -> None:
    run = await finished(client, app, await start_run(client, await add_event(client), "judge"))
    assert (await client.post(f"/api/runs/{run['id']}/cancel")).status_code == 409
    assert (await client.get(f"/api/runs/{run['id']}")).json() == run
    assert (await client.post("/api/runs/999/cancel")).status_code == 404
    assert (await client.get("/api/runs/999")).status_code == 404


@pytest.mark.parametrize("roles", [("judge",), ("news", "judge")])
async def test_no_forecast_when_the_report_comes_during_the_run(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake, roles: tuple[str, ...]
) -> None:
    event_id = await add_event(client)

    async def report() -> None:
        at = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
        await client.patch(f"/api/events/{event_id}", json={"report_at": at})

    fake.answer = lambda _, __: report()
    run = await finished(client, app, await start_run(client, event_id, *roles))
    assert run["status"] == "failed"
    assert "report time passed" in run["error"]
    assert len(fake.prompts) == 1  # Nothing is spent after it either.


async def test_changes_of_the_event_during_and_after_a_run(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    event_id = await add_event(client)
    url = f"/api/events/{event_id}"
    later = datetime.now(UTC) + timedelta(days=60)

    async def edit() -> None:
        changes = {"report_at": later.isoformat(), "eps_estimate": "9.99"}
        assert (await client.patch(url, json=changes)).status_code == 200

    fake.answer = lambda _, __: edit()
    run = await finished(client, app, await start_run(client, event_id, "judge"))
    # The estimate is the one that the judge saw, the time the one at the lock.
    forecast = run["forecasts"][0]
    assert forecast["eps_estimate"] == "1.4500"
    assert datetime.fromisoformat(forecast["report_at"]) == later

    # The report turns out to have come before the lock.
    earlier = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert (await client.patch(url, json={"report_at": earlier})).status_code == 200
    after = (await client.get(f"/api/runs/{run['id']}")).json()["forecasts"][0]
    scoring = {**forecast["scoring"], "not_scored_because": "locked_late"}
    assert after == {**forecast, "locked_in_time": False, "scoring": scoring}

    # From here on a new run could know the result.
    reopened = await client.patch(url, json={"report_at": later.isoformat()})
    assert reopened.status_code == 409
    assert (await client.patch(url, json={"eps_estimate": "1.50"})).status_code == 200


async def test_an_event_that_no_run_used_can_be_corrected_freely(client: AsyncClient) -> None:
    event_id = await add_event(client, report_at="2020-04-22T07:00:00+02:00")
    moved = await client.patch(f"/api/events/{event_id}", json={"report_at": "2099-01-01T00:00Z"})
    assert moved.status_code == 200


async def test_requests_that_cannot_run_are_refused(client: AsyncClient) -> None:
    event_id = await add_event(client)
    lineup_id = await add_lineup(client, "judge")
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).isoformat()

    async def status(event: int = event_id, **changes: Any) -> int:
        body = {"lineup_id": lineup_id, "documents": [document()], **changes}
        return (await client.post(f"/api/events/{event}/runs", json=body)).status_code

    assert await status(event=999) == 404
    assert await status(lineup_id=999) == 404
    assert await status(documents=[]) == 422
    assert await status(documents=[document(), document(published_at=tomorrow)]) == 422
    assert await status(documents=[document(url="javascript:alert(1)")]) == 422
    assert await status(budget_usd="2.01") == 422
    assert await status(budget_usd="0") == 422
    # The test app has no key for OpenRouter.
    paid = await add_lineup(client, "judge", model="openrouter:vendor/model")
    assert await status(lineup_id=paid) == 409

    past = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    await client.patch(f"/api/events/{event_id}", json={"report_at": past})
    assert await status() == 409


async def test_a_crash_leaves_no_open_run(
    client: AsyncClient, app: FastAPI, settings: Settings, fake: ScriptedFake
) -> None:
    fake.highest, fake.delay = Decimal("0.05"), 60
    done = await finished_first(client, app, fake)
    run = await start_run(client, done["event_id"], "judge", "judge")
    await in_flight(fake, 2)

    # A second service on the same database sees what a restart after a crash would.
    restarted = create_app(settings, {})
    async with restarted.router.lifespan_context(restarted):
        shown = (await client.get(f"/api/runs/{run['id']}")).json()
    assert shown["status"] == "failed"
    assert "stopped during this run" in shown["error"]
    assert Decimal(shown["spent_usd"]) == Decimal("0.10")
    assert {a["state"] for a in shown["agents"]} == {"stopped"}
    assert (await client.get(f"/api/runs/{done['id']}")).json() == done


async def finished_first(client: AsyncClient, app: FastAPI, fake: ScriptedFake) -> dict[str, Any]:
    delay, fake.delay = fake.delay, 0
    run = await finished(client, app, await start_run(client, await add_event(client), "judge"))
    fake.delay = delay
    return run


@asynccontextmanager
async def outage(server: URL, database: URL) -> AsyncIterator[None]:
    """Cuts all connections and refuses new ones, like a restart of Postgres."""
    name = database.database

    async def order(statement: str) -> None:
        await asyncio.to_thread(run_on_server, server, statement)

    await order(f"ALTER DATABASE {name} ALLOW_CONNECTIONS false")
    await order(f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{name}'")
    try:
        yield
    finally:
        await order(f"ALTER DATABASE {name} ALLOW_CONNECTIONS true")


async def test_a_run_ends_even_if_the_database_was_away(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake, server: URL, database: URL
) -> None:
    fake.highest, fake.delay = Decimal("0.05"), 0.3
    run = await start_run(client, await add_event(client), "judge", "judge")
    await in_flight(fake, 2)
    async with outage(server, database):
        await asyncio.sleep(1)
    run = await finished(client, app, run)
    assert run["status"] == "failed"
    assert Decimal(run["spent_usd"]) == Decimal("0.10")


async def test_shutdown_does_not_wait_for_the_database(
    client: AsyncClient,
    app: FastAPI,
    settings: Settings,
    fake: ScriptedFake,
    server: URL,
    database: URL,
) -> None:
    fake.delay = 60
    run = await start_run(client, await add_event(client), "judge")
    await in_flight(fake, 1)
    async with outage(server, database), asyncio.timeout(10):
        await app.state.runner.close()
    assert fake.active == 0
    # The next start ends what this one had to leave open.
    assert (await client.get(f"/api/runs/{run['id']}")).json()["status"] == "running"
    restarted = create_app(settings, {})
    async with restarted.router.lifespan_context(restarted):
        assert (await finished(client, app, run))["status"] == "failed"


async def test_shutdown_closes_the_runs_in_flight(settings: Settings, fake: ScriptedFake) -> None:
    fake.highest, fake.delay = Decimal("0.05"), 60
    app = create_app(settings, {"fake": fake})
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client,
    ):
        event_id = await add_event(client)
        for _ in range(2):
            await start_run(client, event_id, *["judge"] * 6)
        await in_flight(fake, 8)
    assert fake.active == 0
    assert await query(app, "SELECT count(*) FROM runs WHERE status = 'failed'") == 2
    assert await query(app, OPEN) == 0
    await app.state.sessions.kw["bind"].dispose()


async def test_a_run_stopped_before_its_first_step_is_closed(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    run = await finished(
        client, app, await start_run(client, await add_event(client), "news", "judge")
    )
    async with app.state.sessions.begin() as session:
        run_id = await session.scalar(text(COPY_RUN))
    app.state.runner.start(run_id)
    await app.state.runner.stop(run_id)
    assert (await finished(client, app, {**run, "id": run_id}))["status"] == "failed"


def test_the_key_is_not_part_of_what_objects_print(settings: Settings) -> None:
    keyed = settings.model_copy(update={"openrouter_api_key": SecretStr("sk-or-very-secret")})
    assert "sk-or-very-secret" not in repr(keyed)
    assert "sk-or-very-secret" not in repr(create_app(keyed).state.runner.tools)
