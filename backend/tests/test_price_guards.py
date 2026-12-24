"""One test for each line that keeps price questions honest and that no other test would miss."""

from collections.abc import AsyncIterator, Iterable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.config import Settings
from stockme.db import (
    LOCK_TOO_LONG_AGO,
    ROW_NEVER_CHANGES,
    WRONG_REPORT_TIME,
    SessionFactory,
    error_code,
)
from stockme.main import create_app
from stockme.models import Company
from tests.helpers import ScriptedFake, add_event, add_lineup, start_run
from tests.price_helpers import (
    LAST_DAY,
    FakeCloses,
    Price,
    add_microsoft,
    ask_price,
    forecast_price,
    let_the_day_end,
    move_lock,
)

CHECK_VIOLATION = "23514"


class WatchedCloses(FakeCloses):
    """Writes down in which kind of transaction it was asked, and for which days."""

    def __init__(self) -> None:
        super().__init__()
        self.isolation: set[str] = set()
        self.days: list[date] = []
        self.wrong_day = False

    async def close_on(self, session: AsyncSession, company: Company, day: date) -> Price | None:
        self.isolation.add(str(await session.scalar(text("SHOW transaction_isolation"))))
        self.days.append(day)
        found = await super().close_on(session, company, day)
        if found and self.wrong_day:
            return replace(found, day=day - timedelta(days=1))
        return found

    async def closes_between(
        self, session: AsyncSession, companies: Iterable[int], first: date, last: date
    ) -> dict[int, dict[date, Price]]:
        self.isolation.add(str(await session.scalar(text("SHOW transaction_isolation"))))
        self.days += [first, last]
        return await super().closes_between(session, companies, first, last)


@pytest.fixture
def closes() -> WatchedCloses:
    closes = WatchedCloses()
    closes.put(LAST_DAY, "420")
    return closes


@pytest.fixture
async def app(
    settings: Settings, fake: ScriptedFake, closes: WatchedCloses
) -> AsyncIterator[FastAPI]:
    app = create_app(settings, {"fake": fake}, closes=closes)
    async with app.router.lifespan_context(app):
        await app.state.recorder.close()
        yield app


@pytest.fixture
def sessions(app: FastAPI) -> SessionFactory:
    factory: SessionFactory = app.state.sessions
    return factory


async def refusal(sessions: SessionFactory, statement: str) -> str | None:
    """Like somebody who has switched ordinary triggers and foreign keys off. Empty if it works."""
    async with sessions() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        try:
            await session.execute(text(statement))
        except DBAPIError as error:
            return error_code(error)
        return None


async def test_reports_and_questions_keep_their_numbers(
    client: AsyncClient, sessions: SessionFactory
) -> None:
    """Also before the first run, or the number could lead to another subject later."""
    event_id = await add_event(client)
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    for table, number in (("earnings_events", event_id), ("price_questions", question["id"])):
        change = f"UPDATE {table} SET id = 999 WHERE id = {number}"
        assert await refusal(sessions, change) == ROW_NEVER_CHANGES, table
    assert await refusal(sessions, f"UPDATE earnings_events SET id = {event_id}") is None


async def test_a_day_does_not_close_before_it_begins(
    client: AsyncClient, sessions: SessionFactory
) -> None:
    company_id = await add_microsoft(client)
    insert = """
        INSERT INTO price_questions (company_id, day, level, level_kind, last_close,
            last_close_day, currency, horizon, lock_before, closes_at)
        VALUES ({}, current_date + 9, 1, 'last_close', 1, current_date - 1, 'USD', 'week',
            now() + interval '1 day', (current_date + 9)::timestamp AT TIME ZONE 'UTC' {})
    """
    early = insert.format(company_id, "- interval '1 second'")
    assert await refusal(sessions, early) == CHECK_VIOLATION
    assert await refusal(sessions, insert.format(company_id, "")) is None


FORECAST = """
    INSERT INTO forecasts (run_id, event_id, question, median, geometric_mean, mean, currency,
        eps_basis, report_at, statement, digest)
    SELECT f.run_id, {event_id}, '{question}', 0.9, 0.9, 0.9, f.currency, {eps_basis},
        f.report_at, f.statement, f.digest
    FROM forecasts f WHERE f.run_id = {run_id} LIMIT 1
"""


async def test_a_forecast_carries_the_subject_and_kind_of_its_run(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory
) -> None:
    company_id = await add_microsoft(client)
    question = await ask_price(client, company_id, horizon="week")
    # With the same deadline, so only the number of the question can tell them apart.
    other = await ask_price(client, company_id, horizon="week", level="421")
    assert other["lock_before"] == question["lock_before"]
    run = await forecast_price(client, app, question["id"])
    price = {"run_id": run["id"], "question": "closes_above", "eps_basis": "NULL"}
    wrong = FORECAST.format(event_id=other["id"], **price)
    assert await refusal(sessions, wrong) == WRONG_REPORT_TIME
    about_report = price | {"question": "eps_beat", "eps_basis": "'gaap'"}
    wrong = FORECAST.format(event_id=question["id"], **about_report)
    assert await refusal(sessions, wrong) == WRONG_REPORT_TIME

    earnings_id = await add_event(client)
    earnings = await start_run(client, earnings_id, "judge")
    await app.state.runner.wait(earnings["id"])
    wrong = FORECAST.format(event_id=earnings_id, **price | {"run_id": earnings["id"]})
    assert await refusal(sessions, wrong) == WRONG_REPORT_TIME


@pytest.mark.parametrize(("ago", "code"), [(280, None), (301, LOCK_TOO_LONG_AGO)])
async def test_a_market_price_belongs_to_the_moment_of_the_lock(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory, ago: int, code: str | None
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    run = await forecast_price(client, app, question["id"])
    await move_lock(app, run["id"], datetime.now(UTC) - timedelta(seconds=ago))
    insert = (
        "INSERT INTO market_prices (forecast_id, status) "
        f"SELECT id, 'no_market' FROM forecasts WHERE run_id = {run['id']}"
    )
    assert await refusal(sessions, insert) == code


async def test_after_the_deadline_no_further_call_is_paid(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    lineup_id = await add_lineup(client, "news", "judge")

    async def takes_too_long() -> None:
        await let_the_day_end(app, question["id"])

    fake.answer = lambda prompt, number: takes_too_long() if number == 1 else None
    run = await forecast_price(client, app, question["id"], lineup_id)
    assert (run["status"], "deadline" in run["error"]) == ("failed", True)
    assert len(fake.prompts) == 1


async def test_a_subject_stays_as_long_as_a_run_knows_its_number(
    client: AsyncClient, app: FastAPI, sessions: SessionFactory
) -> None:
    """Even if somebody has already got rid of the report itself."""
    event_id = await add_event(client)
    run = await start_run(client, event_id, "judge")
    await app.state.runner.wait(run["id"])
    async with sessions.begin() as session:
        for name in ("protect", "remove_subject"):
            await session.execute(
                text(f"ALTER TABLE earnings_events DISABLE TRIGGER earnings_events_{name}")
            )
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        await session.execute(text(f"DELETE FROM earnings_events WHERE id = {event_id}"))
    delete = f"DELETE FROM subjects WHERE id = {event_id}"
    assert await refusal(sessions, delete) == ROW_NEVER_CHANGES


async def test_the_recorder_reads_all_closes_at_one_moment_and_only_of_ended_days(
    client: AsyncClient, app: FastAPI, closes: WatchedCloses, caplog: pytest.LogCaptureFixture
) -> None:
    company_id = await add_microsoft(client)
    ended = await ask_price(client, company_id, horizon="week")
    open_one = await ask_price(client, company_id, horizon="month")
    for question in (ended, open_one):  # Both are there, even the one of a day to come.
        closes.put(date.fromisoformat(question["day"]), "421")
    await let_the_day_end(app, ended["id"])
    assert await app.state.recorder.record_due() == 1
    assert closes.isolation == {"repeatable read"}
    assert set(closes.days) == {date.fromisoformat(ended["day"]), LAST_DAY}
    assert caplog.text == ""


async def test_a_close_of_another_day_is_no_result(
    client: AsyncClient, app: FastAPI, closes: WatchedCloses, caplog: pytest.LogCaptureFixture
) -> None:
    question = await ask_price(client, await add_microsoft(client), horizon="week")
    await let_the_day_end(app, question["id"])
    closes.put(date.fromisoformat(question["day"]), "421")
    closes.wrong_day = True
    assert await app.state.recorder.record_due() == 0
    assert "ValueError" in caplog.text
    results: list[Any] = (await client.get(f"/api/price-questions/{question['id']}/results")).json()
    assert results == []
