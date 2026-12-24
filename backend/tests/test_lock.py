"""The lock against somebody with direct access to the database."""

import asyncio
import json
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.db import (
    REPORT_TIME_PASSED,
    ROW_NEVER_CHANGES,
    WRONG_REPORT_TIME,
    SessionFactory,
    error_code,
)
from tests.helpers import COPY_RUN, add_event, start_run

# Copies a locked forecast to a new run of the same event, with chosen times.
FORGE = """
    INSERT INTO forecasts (run_id, event_id, question, median, geometric_mean, mean,
        eps_estimate, eps_basis, currency, report_at, locked_at, statement, digest)
    SELECT :run, f.event_id, f.question, 0.9, 0.9, 0.9, f.eps_estimate, f.eps_basis, f.currency,
        {report_at}, {locked_at}, f.statement, f.digest
    FROM forecasts f WHERE f.question = 'eps_beat' LIMIT 1
"""


@pytest.fixture
def sessions(app: FastAPI) -> SessionFactory:
    factory: SessionFactory = app.state.sessions
    return factory


@pytest.fixture
async def locked(client: AsyncClient, app: FastAPI) -> dict[str, Any]:
    run = await start_run(client, await add_event(client), "news", "judge", "judge")
    await app.state.runner.wait(run["id"])
    shown: dict[str, Any] = (await client.get(f"/api/runs/{run['id']}")).json()
    assert shown["status"] == "done"
    return shown


async def refusal(session: AsyncSession, statement: str, **values: Any) -> str | None:
    with pytest.raises(DBAPIError) as caught:
        await session.execute(text(statement), values)
    await session.rollback()
    return error_code(caught.value)


@pytest.mark.parametrize("replica", [False, True])
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE forecasts SET median = 0.9",
        "DELETE FROM forecasts",
        "TRUNCATE forecasts CASCADE",
        "UPDATE votes SET yes = 1",
        "DELETE FROM votes",
        "TRUNCATE votes",
        "INSERT INTO votes SELECT v.forecast_id, a.id, 1, 0, 0.99 "
        "FROM votes v, lineup_agents a WHERE a.role = 'news' LIMIT 1",
        "INSERT INTO votes SELECT * FROM votes ON CONFLICT (forecast_id, agent_id) "
        "DO UPDATE SET yes = 1",
        "UPDATE lineup_agents SET model = 'fake:other'",
        "INSERT INTO lineup_agents (lineup_id, position, role, model) "
        "SELECT id, 99, 'judge', 'fake:added' FROM lineups",
        # What gives a forecast its meaning.
        "UPDATE runs SET id = id + 1",
        "UPDATE runs SET event_id = event_id + 1",
        "UPDATE runs SET lineup_id = lineup_id + 1",
        "UPDATE runs SET eps_estimate = 0.01",
        "UPDATE runs SET eps_basis = 'gaap'",
        "UPDATE runs SET currency = 'USD'",
        "UPDATE runs SET budget_usd = 1",
        "UPDATE runs SET prompt_version = '0'",
        "UPDATE runs SET started_at = started_at - interval '1 day'",
        "UPDATE run_documents SET text = 'Something else'",
        "UPDATE earnings_events SET id = id + 1",
        "UPDATE earnings_events SET company_id = company_id + 1",
        "UPDATE earnings_events SET period = '2027-Q2'",
        "UPDATE companies SET id = id + 1",
        # What a forecast refers to, and the record of how it came about.
        "DELETE FROM runs",
        "DELETE FROM run_agents",
        "DELETE FROM run_documents",
        "DELETE FROM agent_calls",
        "TRUNCATE run_documents",
        "TRUNCATE agent_calls",
        "DELETE FROM earnings_events",
        "DELETE FROM companies",
        "TRUNCATE runs CASCADE",
        "TRUNCATE earnings_events CASCADE",
        "TRUNCATE companies CASCADE",
        "TRUNCATE lineups CASCADE",
    ],
)
async def test_nothing_locked_can_change(
    client: AsyncClient,
    sessions: SessionFactory,
    locked: dict[str, Any],
    statement: str,
    replica: bool,
) -> None:
    async with sessions() as session:
        if replica:  # A setting that switches ordinary triggers off.
            await session.execute(text("SET session_replication_role = replica"))
        assert await refusal(session, statement) == ROW_NEVER_CHANGES
        await session.execute(text("RESET session_replication_role"))
    assert (await client.get(f"/api/runs/{locked['id']}")).json() == locked


async def test_an_event_without_runs_is_still_free(
    client: AsyncClient, sessions: SessionFactory
) -> None:
    await add_event(client)
    async with sessions.begin() as session:
        await session.execute(text("UPDATE earnings_events SET period = '2027-Q2'"))
        await session.execute(text("DELETE FROM earnings_events"))
        await session.execute(text("DELETE FROM companies"))


async def test_the_statement_remembers_a_company_that_changed_its_name(
    client: AsyncClient, sessions: SessionFactory, locked: dict[str, Any]
) -> None:
    async with sessions.begin() as session:
        await session.execute(text("UPDATE companies SET name = 'New', ticker = 'NEW'"))
    after = (await client.get(f"/api/runs/{locked['id']}")).json()
    assert after == locked
    for forecast in after["forecasts"]:
        proven = json.loads(forecast["statement"])
        assert (proven["company"], proven["ticker"]) == ("Example AG", "EXA")


async def copy_run(session: AsyncSession) -> int:
    run_id: int = (await session.scalars(text(COPY_RUN))).one()
    await session.commit()
    return run_id


async def report_in(session: AsyncSession, seconds: float) -> None:
    await session.execute(
        text("UPDATE earnings_events SET report_at = clock_timestamp() + :s * interval '1 second'"),
        {"s": seconds},
    )
    await session.commit()


async def test_no_forecast_after_the_report(
    sessions: SessionFactory, locked: dict[str, Any]
) -> None:
    real_time = "(SELECT report_at FROM earnings_events)"
    async with sessions() as session:
        run_id = await copy_run(session)
        await report_in(session, -1)
        forged = FORGE.format(report_at=real_time, locked_at="'2020-01-01'")
        assert await refusal(session, forged, run=run_id) == REPORT_TIME_PASSED

        # Claiming another report time does not help.
        forged = FORGE.format(report_at="now() + interval '1 day'", locked_at="now()")
        assert await refusal(session, forged, run=run_id) == WRONG_REPORT_TIME

        # Neither does a temporary table that hides the real one.
        await session.execute(
            text(
                "CREATE TEMP TABLE earnings_events AS SELECT id, company_id, "
                "now() + interval '1 day' AS report_at FROM public.earnings_events"
            )
        )
        forged = FORGE.format(report_at=real_time, locked_at="now()")
        assert await refusal(session, forged, run=run_id) == WRONG_REPORT_TIME


async def test_a_waiting_transaction_cannot_commit_after_the_report(
    sessions: SessionFactory, locked: dict[str, Any]
) -> None:
    forged = FORGE.format(report_at="(SELECT report_at FROM earnings_events)", locked_at="now()")
    async with sessions() as session:
        run_id = await copy_run(session)
        await report_in(session, 0.4)
        await session.execute(text(forged), {"run": run_id})
        await asyncio.sleep(0.5)
        with pytest.raises(DBAPIError) as caught:
            await session.commit()
        assert error_code(caught.value) == REPORT_TIME_PASSED
        await session.rollback()
        assert await session.scalar(text("SELECT count(*) FROM forecasts")) == 2


async def test_the_lock_time_is_the_databases_own(
    sessions: SessionFactory, locked: dict[str, Any]
) -> None:
    forged = FORGE.format(
        report_at="(SELECT report_at FROM earnings_events)", locked_at="'2020-01-01'"
    )
    async with sessions() as session:
        run_id = await copy_run(session)
        await session.execute(text(forged), {"run": run_id})
        backdated = "SELECT count(*) FROM forecasts WHERE locked_at < now() - interval '1 minute'"
        assert await session.scalar(text(backdated)) == 0


async def test_a_digest_must_fit_its_statement(
    sessions: SessionFactory, locked: dict[str, Any]
) -> None:
    forged = FORGE.format(
        report_at="(SELECT report_at FROM earnings_events)", locked_at="now()"
    ).replace("f.statement,", "f.statement || ' ',")
    async with sessions() as session:
        run_id = await copy_run(session)
        assert await refusal(session, forged, run=run_id) == "23514"  # check constraint
