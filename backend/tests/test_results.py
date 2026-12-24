"""Results: recorded after the report, corrected in the open, never changed."""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.db import (
    NOTHING_TO_CORRECT,
    REPORT_CANNOT_REOPEN,
    REPORT_NOT_OUT_YET,
    RESULT_EXISTS,
    ROW_NEVER_CHANGES,
    SessionFactory,
    error_code,
)
from tests.helpers import (
    CORRECTION,
    EPS_RESULT,
    INDEX_RESULT,
    ScriptedFake,
    add_event,
    add_result,
    report_is_out,
    start_run,
)

SERIALIZATION_FAILURE = "40001"
AN_HOUR_AGO = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
NEXT_WEEK = (datetime.now(UTC) + timedelta(days=7)).isoformat()
INSERT = """
    INSERT INTO results (event_id, question, reported_eps, eps_basis, currency, source_url, reason)
    SELECT id, 'eps_beat', 2, 'ifrs', 'EUR', 'https://example.com', {reason} FROM earnings_events
"""
FIRST = INSERT.format(reason="NULL")
SECOND = INSERT.format(reason="'A typo'")
MOVE = "UPDATE earnings_events SET report_at = clock_timestamp() + interval '1 day'"


@pytest.fixture
def sessions(app: FastAPI) -> SessionFactory:
    factory: SessionFactory = app.state.sessions
    return factory


@pytest.fixture
async def reported(client: AsyncClient) -> int:
    """An event whose report is out. No agent worked on it."""
    return await add_event(client, report_at=AN_HOUR_AGO)


async def refusal(session: AsyncSession, statement: str) -> str | None:
    with pytest.raises(DBAPIError) as caught:
        await session.execute(text(statement))
    await session.rollback()
    return error_code(caught.value)


async def test_a_result_keeps_the_facts_and_where_they_are_from(
    client: AsyncClient, reported: int
) -> None:
    eps = await add_result(client, reported, EPS_RESULT)
    index = await add_result(client, reported, INDEX_RESULT)
    assert eps.items() >= {**EPS_RESULT, "number": 1, "event_eps_estimate": "1.4500"}.items()
    assert (eps["share_change_pct"], eps["index_name"], eps["reason"]) == (None, None, None)
    recorded = datetime.fromisoformat(eps["recorded_at"])
    assert abs(datetime.now(UTC) - recorded) < timedelta(minutes=1)

    assert (index["share_change_pct"], index["index_change_pct"]) == ("3.2500", "-0.4000")
    assert (index["index_name"], index["event_eps_estimate"]) == ("DAX", None)
    shown = await client.get(f"/api/events/{reported}/results")
    assert shown.json() == [index, eps]


async def test_a_correction_is_a_new_row_with_a_reason(client: AsyncClient, reported: int) -> None:
    url = f"/api/events/{reported}/results"
    early = await client.post(url, json={**EPS_RESULT, **CORRECTION})
    assert early.status_code == 409
    assert "nothing to correct" in early.json()["detail"]

    first = await add_result(client, reported, EPS_RESULT)
    again = await client.post(url, json=EPS_RESULT)
    assert again.status_code == 409
    assert "give a reason" in again.json()["detail"]

    # The estimate of the first recording stays, even if the event is edited in between.
    await client.patch(f"/api/events/{reported}", json={"eps_estimate": "9"})
    correction = {**EPS_RESULT, "reported_eps": "1.4000", "reason": " A typo ", "corrects": 1}
    second = await add_result(client, reported, correction)
    assert (second["number"], second["reason"]) == (2, "A typo")
    assert second["event_eps_estimate"] == first["event_eps_estimate"] == "1.4500"
    assert (await client.get(url)).json() == [second, first]
    # The other question has its own history.
    assert (await add_result(client, reported, INDEX_RESULT))["number"] == 1


async def test_no_result_before_the_report(client: AsyncClient, sessions: SessionFactory) -> None:
    event_id = await add_event(client)
    response = await client.post(f"/api/events/{event_id}/results", json=EPS_RESULT)
    assert response.status_code == 409
    assert "not passed yet" in response.json()["detail"]
    async with sessions() as session:
        claimed = FIRST.replace("reason)", "reason, recorded_at)").replace(
            "NULL FROM", "NULL, '2100-01-01' FROM"
        )
        assert await refusal(session, claimed) == REPORT_NOT_OUT_YET
        await session.execute(text("SET session_replication_role = replica"))
        assert await refusal(session, FIRST) == REPORT_NOT_OUT_YET
    assert (await client.get(f"/api/events/{event_id}/results")).json() == []


@pytest.mark.parametrize(
    "bad",
    [
        {"question": "whatever"},
        {"reported_eps": "NaN"},
        {"reported_eps": "1.23456"},
        {"reported_eps": None},
        {"eps_basis": "whatever"},
        {"currency": "EURO"},
        {"source_url": "javascript:alert(1)"},
        {"source_url": None},
        {"reason": "  ", "corrects": 1},
        {"reason": "a\x00b", "corrects": 1},
        {"reason": "A typo"},
        {"corrects": 1},
        {"reason": "A typo", "corrects": 0},
        {"share_change_pct": "1"},
        {**INDEX_RESULT, "reported_eps": "1"},
        {"beat": True},
    ],
)
async def test_bad_results_are_refused(
    client: AsyncClient, reported: int, bad: dict[str, Any]
) -> None:
    url = f"/api/events/{reported}/results"
    assert (await client.post(url, json={**EPS_RESULT, **bad})).status_code == 422


async def test_a_share_cannot_lose_more_than_everything(client: AsyncClient, reported: int) -> None:
    url = f"/api/events/{reported}/results"
    impossible = {**INDEX_RESULT, "share_change_pct": "-100.01"}
    assert (await client.post(url, json=impossible)).status_code == 422
    assert (await client.post(url, json={**INDEX_RESULT, "eps_basis": "ifrs"})).status_code == 422


async def test_results_need_an_event_and_json(client: AsyncClient, reported: int) -> None:
    assert (await client.post("/api/events/999/results", json=EPS_RESULT)).status_code == 404
    assert (await client.get("/api/events/999/results")).status_code == 404
    # What another website could send without asking first.
    simple = await client.post(
        f"/api/events/{reported}/results", content="{}", headers={"content-type": "text/plain"}
    )
    assert simple.status_code == 422


@pytest.mark.parametrize("replica", [False, True])
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE results SET reported_eps = 9",
        "UPDATE results SET source_url = 'https://example.com/other'",
        "UPDATE results SET recorded_at = now()",
        "DELETE FROM results",
        "TRUNCATE results",
        "TRUNCATE earnings_events CASCADE",
        "DELETE FROM earnings_events",
        "DELETE FROM companies",
        "UPDATE companies SET id = id + 1",
        "UPDATE earnings_events SET id = id + 1",
        "UPDATE earnings_events SET period = '2027-Q2'",
        "UPDATE earnings_events SET company_id = company_id + 1",
    ],
)
async def test_a_result_holds_against_raw_sql(
    client: AsyncClient, sessions: SessionFactory, reported: int, statement: str, replica: bool
) -> None:
    result = await add_result(client, reported, EPS_RESULT)
    async with sessions() as session:
        if replica:  # A setting that switches ordinary triggers off.
            await session.execute(text("SET session_replication_role = replica"))
        assert await refusal(session, statement) == ROW_NEVER_CHANGES
        await session.execute(text("RESET session_replication_role"))
    assert (await client.get(f"/api/events/{reported}/results")).json() == [result]


async def test_raw_sql_cannot_choose_what_the_database_decides(
    client: AsyncClient, sessions: SessionFactory, reported: int
) -> None:
    claimed = """
        INSERT INTO results (event_id, question, reported_eps, eps_basis, currency, source_url,
            number, recorded_at, event_eps_estimate, event_eps_basis, event_currency)
        SELECT id, 'eps_beat', 2, 'ifrs', 'EUR', 'https://example.com',
            5, '2020-01-01', 99, 'gaap', 'USD' FROM earnings_events
    """
    async with sessions() as session:
        await session.execute(text(claimed))
        await session.commit()
        assert await refusal(session, FIRST) == RESULT_EXISTS
        stored = await session.execute(
            text("SELECT number, event_eps_basis, event_currency FROM results")
        )
        assert stored.one() == (1, "ifrs", "EUR")
        incomplete = SECOND.replace("2, 'ifrs'", "NULL, 'ifrs'")
        assert await refusal(session, incomplete) == "23514"  # check constraint
        await session.execute(text("SET session_replication_role = replica"))
        nowhere = SECOND.replace("SELECT id,", "SELECT id + 1,")
        assert await refusal(session, nowhere) == "23503"  # foreign key
    shown = (await client.get(f"/api/events/{reported}/results")).json()[0]
    assert shown["event_eps_estimate"] == "1.4500"
    assert not shown["recorded_at"].startswith("2020")


async def test_a_reported_event_cannot_move_into_the_future(
    client: AsyncClient, reported: int
) -> None:
    url = f"/api/events/{reported}"
    # Without a result or a run it may, because the time may have been a mistake.
    assert (await client.patch(url, json={"report_at": NEXT_WEEK})).status_code == 200
    assert (await client.patch(url, json={"report_at": AN_HOUR_AGO})).status_code == 200
    await add_result(client, reported, INDEX_RESULT)
    moved = await client.patch(url, json={"report_at": NEXT_WEEK})
    assert moved.status_code == 409
    assert "results" in moved.json()["detail"]
    # Within the past it can still be corrected.
    earlier = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    assert (await client.patch(url, json={"report_at": earlier})).status_code == 200


async def test_a_correction_keeps_the_index_of_what_it_corrects(
    client: AsyncClient, sessions: SessionFactory, reported: int
) -> None:
    await add_result(client, reported, INDEX_RESULT)
    async with sessions.begin() as session:
        await session.execute(text("UPDATE companies SET country = 'US'"))
    corrected = await add_result(client, reported, {**INDEX_RESULT, **CORRECTION})
    assert (corrected["number"], corrected["index_name"]) == (2, "DAX")


async def test_what_is_not_a_number_is_refused(
    client: AsyncClient, sessions: SessionFactory, reported: int
) -> None:
    index = (
        "INSERT INTO results (event_id, question, share_change_pct, index_change_pct, "
        "index_name, source_url) SELECT id, 'beats_index', {}, {}, 'DAX', 'x' FROM earnings_events"
    )
    async with sessions() as session:
        for statement in (
            FIRST.replace("2, 'ifrs'", "'NaN', 'ifrs'"),
            index.format("'NaN'", 1),
            index.format(1, "'NaN'"),
        ):
            assert await refusal(session, statement) == "23514"  # check constraint
            endless = statement.replace("NaN", "Infinity")
            assert await refusal(session, endless) == "22003"  # out of range
        event = "UPDATE earnings_events SET eps_estimate = 'NaN'"
        assert await refusal(session, event) == "23514"
        # The result itself refuses it too, should an event ever hold one.
        await session.execute(
            text("ALTER TABLE earnings_events DROP CONSTRAINT ck_earnings_events_eps_estimate")
        )
        await session.execute(text(event))
        await session.commit()

    url = f"/api/events/{reported}/results"
    response = await client.post(url, json=EPS_RESULT)
    assert response.status_code == 409
    assert "Correct the event first" in response.json()["detail"]
    await client.patch(f"/api/events/{reported}", json={"eps_estimate": "1.45"})
    assert (await client.post(url, json=EPS_RESULT)).status_code == 201


async def test_of_two_people_at_once_only_one_is_first(client: AsyncClient, reported: int) -> None:
    url = f"/api/events/{reported}/results"
    answers = await asyncio.gather(*(client.post(url, json=EPS_RESULT) for _ in range(6)))
    assert sorted(a.status_code for a in answers) == [201] + [409] * 5
    # Of several corrections of the same result as well, whether they say the same or not.
    for newest in (1, 2):
        bodies = [
            {**EPS_RESULT, "reported_eps": eps, "reason": "Again", "corrects": newest}
            for eps in ("1.4", "1.4", "1.4", "1.3")
        ]
        answers = await asyncio.gather(*(client.post(url, json=body) for body in bodies))
        assert sorted(a.status_code for a in answers) == [201] + [409] * 3
    assert [r["number"] for r in (await client.get(url)).json()] == [3, 2, 1]


async def test_a_correction_names_the_newest_result(
    client: AsyncClient, sessions: SessionFactory, reported: int
) -> None:
    url = f"/api/events/{reported}/results"
    await add_result(client, reported, EPS_RESULT)
    correction = {**EPS_RESULT, "reported_eps": "1.4", **CORRECTION}
    second = await add_result(client, reported, correction)
    again = await client.post(url, json=correction)
    assert again.status_code == 409
    assert "is number 2, not 1" in again.json()["detail"]
    ahead = await client.post(url, json={**correction, "corrects": 3})
    assert ahead.status_code == 409
    # The other question counts for itself.
    await add_result(client, reported, INDEX_RESULT)
    assert (await add_result(client, reported, {**INDEX_RESULT, **CORRECTION}))["number"] == 2
    assert (await client.get(url)).json()[2] == second
    # What was refused holds nobody up and left nothing behind.
    async with sessions() as session:
        assert await session.scalar(text("SELECT count(*) FROM results")) == 4


async def test_a_correction_waits_for_one_that_is_being_stored(
    client: AsyncClient, sessions: SessionFactory, reported: int
) -> None:
    """At the same moment for sure: the other one is written but not committed yet."""
    await add_result(client, reported, EPS_RESULT)
    url = f"/api/events/{reported}/results"
    async with sessions() as session:
        await session.execute(text(SECOND))
        sent = asyncio.create_task(client.post(url, json={**EPS_RESULT, **CORRECTION}))
        await asyncio.sleep(0.2)
        assert not sent.done()
        await session.commit()
    assert (await sent).status_code == 409
    assert [r["number"] for r in (await client.get(url)).json()] == [2, 1]


async def waits_for(first: AsyncSession, second: AsyncSession, statement: str) -> str | None:
    """Runs the statement in the second session until the first one has committed."""
    running = asyncio.create_task(second.execute(text(statement)))
    await asyncio.sleep(0.2)
    assert not running.done()
    await first.commit()
    try:
        await running
    except DBAPIError as error:
        await second.rollback()
        return error_code(error)
    await second.commit()
    return None


async def test_a_result_and_a_new_report_time_wait_for_each_other(
    sessions: SessionFactory, reported: int
) -> None:
    async with sessions() as one, sessions() as two:
        await one.execute(text(MOVE))
        assert await waits_for(one, two, FIRST) == REPORT_NOT_OUT_YET

        await one.execute(text("UPDATE earnings_events SET report_at = clock_timestamp()"))
        await one.commit()
        await one.execute(text(FIRST))
        assert await waits_for(one, two, MOVE) == REPORT_CANNOT_REOPEN


async def test_an_old_view_of_the_data_does_not_help(
    sessions: SessionFactory, reported: int
) -> None:
    """A transaction that keeps seeing the state before the result cannot act on it."""
    for attempt in (FIRST, MOVE):
        async with sessions() as old, sessions() as new:
            await old.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            await old.execute(text("SELECT count(*) FROM results"))
            has_result = await new.scalar(text("SELECT count(*) FROM results"))
            await new.execute(text(SECOND if has_result else FIRST))
            await new.commit()
            assert await refusal(old, attempt) == SERIALIZATION_FAILURE


async def test_a_correction_needs_something_to_correct(
    sessions: SessionFactory, reported: int
) -> None:
    async with sessions() as session:
        assert await refusal(session, SECOND) == NOTHING_TO_CORRECT


async def test_the_runs_of_an_event_are_listed_newest_first(
    client: AsyncClient, app: FastAPI, fake: ScriptedFake
) -> None:
    fake.highest, fake.cost = Decimal("0.05"), Decimal("0.01")
    event_id = await add_event(client)
    url = f"/api/events/{event_id}/runs"
    assert (await client.get(url)).json() == []
    assert (await client.get("/api/events/999/runs")).status_code == 404

    runs = [await start_run(client, event_id, "news", "judge", model=f"fake:{n}") for n in "abc"]
    for run in runs:
        await app.state.runner.wait(run["id"])
    listed = (await client.get(url)).json()
    assert [run["id"] for run in listed] == [run["id"] for run in reversed(runs)]
    full = (await client.get(f"/api/runs/{runs[-1]['id']}")).json()
    assert Decimal(listed[0]["spent_usd"]) == Decimal("0.02")
    counts = ["eps_beat", "beats_index"]
    lab = {"lineup_name": "Test", "made_up": True, "counts_for": counts}
    lab["locked_at"] = full["forecasts"][0]["locked_at"]
    assert listed[0].items() <= {**full, **lab}.items()
    page = (await client.get(url, params={"limit": 1, "offset": 1})).json()
    assert page == listed[1:2]


async def test_an_event_with_a_locked_forecast_takes_its_result(
    client: AsyncClient, app: FastAPI
) -> None:
    event_id = await add_event(client)
    run = await start_run(client, event_id, "judge")
    await app.state.runner.wait(run["id"])
    await report_is_out(app, event_id)
    await add_result(client, event_id, EPS_RESULT)
    shown = (await client.get(f"/api/runs/{run['id']}")).json()
    assert all(forecast["locked_in_time"] for forecast in shown["forecasts"])
