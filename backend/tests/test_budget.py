"""The monthly budget. A provider that is not free stands in for OpenRouter."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError

from stockme.config import Settings
from stockme.db import ROW_NEVER_CHANGES, SessionFactory, error_code
from stockme.forecasting.budget import Budget
from stockme.forecasting.calls import Caller
from stockme.forecasting.monthly import month_of, wait_for_turn
from stockme.forecasting.plan import RunStopped, load_plan
from stockme.main import create_app
from stockme.providers import PROVIDERS
from tests.helpers import COPY_RUN, PaidFake, ScriptedFake, add_event, add_lineup, document

PAID = "openrouter:vendor/model"
LAST_MONTH = "date_trunc('month', now(), 'UTC') - interval '1 microsecond'"


@pytest.fixture
def paid() -> PaidFake:
    """Each call reserves 0.50 and costs 0.20."""
    provider = PaidFake()
    provider.highest, provider.cost = Decimal("0.50"), Decimal("0.20")
    return provider


@pytest.fixture
async def app(settings: Settings, fake: ScriptedFake, paid: PaidFake) -> AsyncIterator[FastAPI]:
    app = create_app(settings, {"fake": fake, "openrouter": paid})
    async with app.router.lifespan_context(app):
        app.state.runner.tools = replace(app.state.runner.tools, pauses=(0.0, 0.0))
        yield app


@pytest.fixture
def sessions(app: FastAPI) -> SessionFactory:
    factory: SessionFactory = app.state.sessions
    return factory


async def budget(client: AsyncClient) -> dict[str, Any]:
    response = await client.get("/api/budget")
    assert response.status_code == 200, response.text
    shown: dict[str, Any] = response.json()
    return shown


async def money(client: AsyncClient) -> tuple[Decimal, Decimal, Decimal]:
    shown = await budget(client)
    return (
        Decimal(shown["spent_usd"]),
        Decimal(shown["open_runs_usd"]),
        Decimal(shown["left_usd"]),
    )


async def set_limit(client: AsyncClient, limit: str) -> None:
    response = await client.put("/api/budget", json={"limit_usd": limit})
    assert response.status_code == 200, response.text
    assert Decimal(response.json()["limit_usd"]) == Decimal(limit)


async def start(
    client: AsyncClient, event_id: int, *models: str, budget_usd: str = "2"
) -> Response:
    agents = [{"role": "judge", "model": model} for model in models or (PAID,)]
    lineup = await client.post("/api/lineups", json={"name": "Test", "agents": agents})
    body = {
        "lineup_id": lineup.json()["id"],
        "documents": [document()],
        "budget_usd": budget_usd,
        "confirm_unscored": True,  # These tests are about the money of the month.
    }
    return await client.post(f"/api/events/{event_id}/runs", json=body)


async def started(client: AsyncClient, event_id: int, *models: str, budget_usd: str = "2") -> int:
    response = await start(client, event_id, *models, budget_usd=budget_usd)
    assert response.status_code == 202, response.text
    run_id: int = response.json()["id"]
    return run_id


async def end(app: FastAPI, run_id: int) -> None:
    await asyncio.wait_for(app.state.runner.wait(run_id), 20)


async def change(sessions: SessionFactory, statement: str) -> None:
    async with sessions.begin() as session:
        await session.execute(text(statement))


async def in_flight(provider: ScriptedFake, count: int) -> None:
    async with asyncio.timeout(10):
        while provider.active < count:  # noqa: ASYNC110  (polling is enough for a test)
            await asyncio.sleep(0.005)


def stop_at_second_call(app: FastAPI, provider: ScriptedFake) -> asyncio.Event:
    """Calls come one by one. From the second on, they wait for the event."""
    go_on = asyncio.Event()

    async def wait(number: int) -> None:
        if number > 1:
            await go_on.wait()

    app.state.runner.tools = replace(app.state.runner.tools, slots=asyncio.Semaphore(1))
    provider.answer = lambda _, number: wait(number)
    return go_on


async def second_call(provider: ScriptedFake) -> None:
    async with asyncio.timeout(10):
        while len(provider.prompts) < 2:  # noqa: ASYNC110  (polling is enough for a test)
            await asyncio.sleep(0.005)


async def waiting_for_a_lock(sessions: SessionFactory, count: int) -> None:
    query = text(
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    async with asyncio.timeout(10), sessions() as session:
        while await session.scalar(query) != count:
            await session.rollback()  # The view stands still within a transaction.
            await asyncio.sleep(0.005)


async def test_no_paid_run_until_a_limit_is_set(client: AsyncClient, app: FastAPI) -> None:
    event_id = await add_event(client)
    shown = await budget(client)
    assert shown["limit_usd"] is None
    assert Decimal(shown["left_usd"]) == 0

    for _ in range(2):
        for models in ([PAID], ["fake:steady", PAID]):  # One paid agent is enough.
            refused = await start(client, event_id, *models)
            assert refused.status_code == 409
            assert "Set one first" in refused.json()["detail"]
        await end(app, await started(client, event_id, "fake:steady"))
        await set_limit(client, "0")  # Means the same as none.

    await set_limit(client, "2")
    await end(app, await started(client, event_id))
    assert await money(client) == (Decimal("0.20"), 0, Decimal("1.80"))


async def test_the_whole_budget_of_a_run_must_fit(client: AsyncClient, app: FastAPI) -> None:
    event_id = await add_event(client)
    await set_limit(client, "2.10")
    await end(app, await started(client, event_id))
    refused = await start(client, event_id)
    assert refused.status_code == 409
    assert "$1.90 of the monthly budget of $2.10 is left" in refused.json()["detail"]
    # Exactly what is left does fit.
    await end(app, await started(client, event_id, budget_usd="1.90"))
    assert (await money(client))[0] == Decimal("0.40")


async def test_an_open_run_counts_in_full(
    client: AsyncClient, app: FastAPI, paid: PaidFake
) -> None:
    event_id = await add_event(client)
    await set_limit(client, "3.50")
    # The first call is done and has cost 0.20, the second is open with 0.50.
    go_on = stop_at_second_call(app, paid)
    run_id = await started(client, event_id, PAID, PAID)
    await second_call(paid)
    assert await money(client) == (Decimal("0.70"), Decimal("1.30"), Decimal("1.50"))
    assert (await start(client, event_id, budget_usd="1.51")).status_code == 409
    # Free lineups always start, and their budget takes nothing away.
    free = await started(client, event_id, "fake:steady")
    assert (await money(client))[2] == Decimal("1.50")

    go_on.set()
    await end(app, run_id)
    await end(app, free)
    assert await money(client) == (Decimal("0.40"), 0, Decimal("3.10"))


async def test_an_open_run_counts_if_only_one_of_its_agents_is_paid(
    client: AsyncClient, paid: PaidFake
) -> None:
    await set_limit(client, "2")
    paid.delay = 60
    await started(client, await add_event(client), "fake:steady", PAID)
    await in_flight(paid, 1)
    assert await money(client) == (Decimal("0.50"), Decimal("1.50"), 0)


async def test_an_open_run_from_last_month_counts(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory
) -> None:
    await set_limit(client, "3")
    await end(app, await started(client, await add_event(client)))
    copy = COPY_RUN.replace("currency, started_at\n", f"currency, {LAST_MONTH}\n")
    assert LAST_MONTH in copy
    await change(sessions, copy)
    assert await money(client) == (Decimal("0.20"), 1, Decimal("1.80"))


async def test_an_open_free_run_takes_nothing(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    event_id = await add_event(client)
    await set_limit(client, "2")
    fake.delay = 60
    await started(client, event_id, "fake:steady")
    await in_flight(fake, 1)
    assert await money(client) == (0, 0, 2)
    await end(app, await started(client, event_id))


async def test_a_cancelled_run_gives_back_what_it_did_not_use(
    client: AsyncClient, paid: PaidFake
) -> None:
    event_id = await add_event(client)
    await set_limit(client, "2")
    paid.delay = 60
    run_id = await started(client, event_id)
    await in_flight(paid, 1)
    assert await money(client) == (Decimal("0.50"), Decimal("1.50"), 0)
    await client.post(f"/api/runs/{run_id}/cancel")
    # The call that was cut off may still be charged.
    assert await money(client) == (Decimal("0.50"), 0, Decimal("1.50"))


async def test_a_call_dearer_than_its_limit_counts_with_its_real_cost(
    client: AsyncClient, app: FastAPI, paid: PaidFake
) -> None:
    event_id = await add_event(client)
    await set_limit(client, "2")
    paid.cost = Decimal(3)
    await end(app, await started(client, event_id))
    assert await money(client) == (3, 0, 0)
    assert (await start(client, event_id, budget_usd="0.01")).status_code == 409


async def test_a_run_over_its_budget_does_not_hide_what_others_may_spend(
    client: AsyncClient, sessions: SessionFactory, paid: PaidFake
) -> None:
    event_id = await add_event(client)
    await set_limit(client, "10")
    paid.delay = 60
    await started(client, event_id)
    dear = await started(client, event_id, budget_usd="1")
    await in_flight(paid, 2)
    # The moment between the answer and the end of the run.
    await change(sessions, f"UPDATE agent_calls SET cost_usd = 3 WHERE run_id = {dear}")
    assert await money(client) == (Decimal("3.50"), Decimal("1.50"), 5)


@pytest.mark.parametrize("default", ["read committed", "repeatable read"])
async def test_two_starts_at_once_cannot_take_the_same_money(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory, database: URL, default: str
) -> None:
    await change(
        sessions,
        f"ALTER DATABASE {database.database} SET default_transaction_isolation = '{default}'",
    )
    await sessions.kw["bind"].dispose()  # New connections take the new default.
    event_id = await add_event(client)
    await set_limit(client, "3")
    async with sessions.begin() as session:
        await wait_for_turn(session)
        both = asyncio.gather(*(start(client, event_id) for _ in range(2)))
        await waiting_for_a_lock(sessions, 2)
        # A free lineup does not have to queue.
        await end(app, await started(client, event_id, "fake:steady"))
    assert sorted(response.status_code for response in await both) == [202, 409]


async def test_a_transaction_can_still_ask_for_a_stricter_level(sessions: SessionFactory) -> None:
    level = text("SHOW transaction_isolation")
    async with sessions() as session:
        assert await session.scalar(level) == "read committed"
        await session.rollback()
        await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        assert await session.scalar(level) == "repeatable read"
        await session.rollback()
        await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
        assert await session.scalar(level) == "repeatable read"


async def test_many_starts_at_once_keep_to_the_limit(client: AsyncClient, paid: PaidFake) -> None:
    event_id = await add_event(client)
    await set_limit(client, "3.50")
    paid.delay = 60
    answers = await asyncio.gather(
        *(start(client, event_id, budget_usd="1") for _ in range(8)),
    )
    assert sorted(response.status_code for response in answers) == [202] * 3 + [409] * 5
    spent, open_runs, left = await money(client)
    assert (spent + open_runs, left) == (3, Decimal("0.50"))


async def test_a_run_cannot_end_while_it_books_a_call(
    client: AsyncClient, sessions: SessionFactory, app: FastAPI, paid: PaidFake
) -> None:
    """Otherwise its money could be given away just before it is spent."""
    await set_limit(client, "2")
    paid.delay = 60
    run_id = await started(client, await add_event(client))
    await in_flight(paid, 1)
    plan = await load_plan(sessions, run_id)
    caller = Caller(run_id, app.state.runner.tools, Budget(plan.budget_usd))
    async with sessions.begin() as session:
        await session.execute(text("UPDATE runs SET status = 'cancelled'"))
        booking = asyncio.create_task(caller._open(plan.agents[0], Decimal("0.50")))
        await waiting_for_a_lock(sessions, 1)
    with pytest.raises(RunStopped):
        await booking


async def test_a_new_month_starts_at_zero(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory
) -> None:
    event_id = await add_event(client)
    await set_limit(client, "2")
    await end(app, await started(client, event_id))
    assert (await start(client, event_id)).status_code == 409

    await change(sessions, f"UPDATE agent_calls SET started_at = {LAST_MONTH}")
    assert await money(client) == (0, 0, 2)
    first_moment = f"{LAST_MONTH} + interval '1 microsecond'"
    await change(sessions, f"UPDATE agent_calls SET started_at = {first_moment}")
    assert (await money(client))[0] == Decimal("0.20")

    await change(sessions, f"UPDATE agent_calls SET started_at = {LAST_MONTH}")
    await end(app, await started(client, event_id))


async def test_a_run_that_is_open_over_the_end_of_a_month(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory, paid: PaidFake
) -> None:
    event_id = await add_event(client)
    await set_limit(client, "2")
    go_on = stop_at_second_call(app, paid)
    run_id = await started(client, event_id, PAID, PAID, PAID)
    await second_call(paid)
    # Both calls were sent last month. The one that is done has used 0.20 of the run's
    # budget for good. The open one may give its 0.50 back, to be spent this month.
    await change(sessions, f"UPDATE agent_calls SET started_at = {LAST_MONTH}")
    assert await money(client) == (0, Decimal("1.80"), Decimal("0.20"))

    go_on.set()
    await end(app, run_id)
    assert await money(client) == (Decimal("0.20"), 0, Decimal("1.80"))


async def test_a_lower_limit_only_stops_new_runs(
    client: AsyncClient, app: FastAPI, paid: PaidFake
) -> None:
    event_id = await add_event(client)
    await set_limit(client, "5")
    go_on = asyncio.Event()

    async def wait() -> None:
        await go_on.wait()

    paid.answer = lambda _, __: wait()
    run_id = await started(client, event_id)
    await in_flight(paid, 1)
    await set_limit(client, "1")
    assert await money(client) == (Decimal("0.50"), Decimal("1.50"), 0)
    assert (await start(client, event_id, budget_usd="0.01")).status_code == 409
    go_on.set()
    await end(app, run_id)
    assert (await client.get(f"/api/runs/{run_id}")).json()["status"] == "done"


async def test_a_new_limit_waits_for_a_start_that_goes_by_the_old_one(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory
) -> None:
    await set_limit(client, "5")
    await end(app, await started(client, await add_event(client)))
    async with sessions.begin() as session:
        await wait_for_turn(session)
        await session.execute(text(COPY_RUN))
        lowering = asyncio.create_task(client.put("/api/budget", json={"limit_usd": "0"}))
        await waiting_for_a_lock(sessions, 1)
    assert Decimal((await lowering).json()["open_runs_usd"]) == 1


@pytest.mark.parametrize(("cost", "spent_before"), [("0.20", "0"), ("0.50", "0"), ("3", "3")])
async def test_money_is_only_free_again_once_the_database_says_so(
    client: AsyncClient,
    app: FastAPI,
    sessions: SessionFactory,
    paid: PaidFake,
    monkeypatch: pytest.MonkeyPatch,
    cost: str,
    spent_before: str,
) -> None:
    await set_limit(client, "2")
    paid.delay = 60
    run_id = await started(client, await add_event(client))
    await in_flight(paid, 1)
    plan = await load_plan(sessions, run_id)
    caller = Caller(run_id, app.state.runner.tools, Budget(plan.budget_usd))
    before = []

    async def fail(self: Caller, call_id: int, **results: Any) -> None:
        before.append(self.budget.spent)
        raise ConnectionError("The database is away")

    monkeypatch.setattr(Caller, "_close", fail)
    paid.delay, paid.cost = 0, Decimal(cost)
    with pytest.raises(ConnectionError):
        await caller._attempt(plan.agents[0], paid, "vendor/model", paid.prompts[0])
    assert before == [Decimal(spent_before)]
    # It is settled in any case, or the other calls would wait for ever.
    assert (caller.budget.spent, caller.budget.held) == (Decimal(cost), 0)
    monkeypatch.undo()


@pytest.mark.parametrize("replica", [False, True])
async def test_an_insert_cannot_choose_the_time_or_number_of_a_limit(
    client: AsyncClient, sessions: SessionFactory, replica: bool
) -> None:
    before = datetime.now(UTC) - timedelta(minutes=1)
    async with sessions() as session:
        if replica:
            await session.execute(text("SET session_replication_role = replica"))
            await session.commit()
        with pytest.raises(DBAPIError):
            await session.execute(
                text("INSERT INTO budget_limits (id, limit_usd) VALUES (2147483647, 9)")
            )
        await session.rollback()
        set_at = await session.scalar(
            text(
                "INSERT INTO budget_limits (limit_usd, set_at) VALUES (9, '2020-01-01') "
                "RETURNING set_at"
            )
        )
        await session.commit()
        await session.execute(text("RESET session_replication_role"))
    assert set_at is not None
    assert set_at > before
    await set_limit(client, "3")


@pytest.mark.parametrize("replica", [False, True])
async def test_every_limit_is_kept(
    client: AsyncClient, sessions: SessionFactory, replica: bool
) -> None:
    before = datetime.now(UTC) - timedelta(minutes=1)
    for limit in ("10", "0", "25.50", "25.50"):
        await set_limit(client, limit)
    async with sessions() as session:
        if replica:  # A setting that switches ordinary triggers off.
            await session.execute(text("SET session_replication_role = replica"))
            await session.commit()
        for statement in (
            "UPDATE budget_limits SET limit_usd = 1000",
            "DELETE FROM budget_limits",
            "TRUNCATE budget_limits",
        ):
            with pytest.raises(DBAPIError) as caught:
                await session.execute(text(statement))
            assert error_code(caught.value) == ROW_NEVER_CHANGES
            await session.rollback()
        await session.execute(text("RESET session_replication_role"))
        rows = await session.execute(
            text("SELECT limit_usd, set_at FROM budget_limits ORDER BY id")
        )
        limits, times = zip(*rows, strict=True)
    assert [str(limit) for limit in limits] == ["10.00", "0.00", "25.50", "25.50"]
    assert before < times[0] < times[1] < times[2] < times[3]


@pytest.mark.parametrize("limit", ["-0.01", "1.001", "NaN", "Infinity", "100000000", None, "much"])
async def test_limits_that_make_no_sense_are_refused(
    client: AsyncClient, limit: str | None
) -> None:
    refused = await client.put("/api/budget", json={"limit_usd": limit})
    assert refused.status_code == 422
    assert (await budget(client))["limit_usd"] is None


async def test_the_interface_may_set_the_limit_and_other_websites_may_not(
    client: AsyncClient,
) -> None:
    for origin, allowed in (("http://localhost:5173", True), ("https://evil.example", False)):
        headers = {"origin": origin, "access-control-request-method": "PUT"}
        answer = await client.options("/api/budget", headers=headers)
        assert (answer.status_code == 200) == allowed


async def test_the_month_ends_when_the_next_one_begins(client: AsyncClient) -> None:
    ends = datetime.fromisoformat((await budget(client))["month_ends_at"])
    assert ends == month_of(datetime.now(UTC))[1]


def test_months_are_calendar_months_in_utc() -> None:
    def at(*parts: int) -> datetime:
        return datetime(*parts, tzinfo=UTC)  # type: ignore[arg-type, misc]

    assert month_of(at(2026, 12, 31, 23, 59, 59)) == (at(2026, 12, 1), at(2027, 1, 1))
    assert month_of(at(2028, 2, 1)) == (at(2028, 2, 1), at(2028, 3, 1))
    # Already January in Berlin, still December in UTC.
    berlin = datetime(2027, 1, 1, 0, 30, tzinfo=timezone(timedelta(hours=1)))
    assert month_of(berlin) == (at(2026, 12, 1), at(2027, 1, 1))


def test_only_the_fake_provider_is_free() -> None:
    assert [provider.name for provider in PROVIDERS if provider.free] == ["fake"]


async def test_the_list_says_which_events_only_have_made_up_forecasts(
    client: AsyncClient, app: FastAPI, paid: PaidFake
) -> None:
    await client.put("/api/budget", json={"limit_usd": "100"})
    fake = await add_lineup(client, "judge")
    real = await add_lineup(client, "judge", model="openrouter:vendor/m")
    agents = [{"role": "judge", "model": model} for model in ("openrouter:vendor/m", "fake:steady")]
    body = {"name": "Mixed", "agents": agents}
    mixed: int = (await client.post("/api/lineups", json=body)).json()["id"]
    none, only_fake, partly, both = [
        await add_event(client, ticker=f"C{number}") for number in range(4)
    ]
    for event_id, lineup_id in ((only_fake, fake), (partly, mixed), (both, fake), (both, real)):
        body = {"lineup_id": lineup_id, "documents": [document()]}
        run = (await client.post(f"/api/events/{event_id}/runs", json=body)).json()
        await app.state.runner.wait(run["id"])
    listed = (await client.get("/api/events")).json()
    assert {event["id"]: event["made_up"] for event in listed} == {
        none: False,
        only_fake: True,
        partly: True,
        both: False,
    }
    # The chance that the page shows large, which is about the estimate if there is one.
    shown = {event["id"]: event["forecast"] for event in listed}
    assert shown[none] is None
    assert {shown[i]["question"] for i in (only_fake, partly, both)} == {"eps_beat"}
    assert [shown[i]["made_up"] for i in (only_fake, partly, both)] == [True, True, False]
    own = (await client.get(f"/api/events/{both}/runs")).json()[0]["id"]
    forecasts = (await client.get(f"/api/runs/{own}")).json()["forecasts"]
    [chance] = [one["median"] for one in forecasts if one["question"] == "eps_beat"]
    assert Decimal(shown[both]["median"]) == Decimal(chance)
    runs = (await client.get(f"/api/events/{both}/runs")).json()
    assert [run["made_up"] for run in runs] == [False, True]
