"""Migrations on a database that is already in use."""

import uuid

import pytest
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import DBAPIError

from stockme.db import ROW_NEVER_CHANGES, error_code
from tests.conftest import migrate, run_on_server

# One run with two calls, and one that ended before its first call.
IN_USE = """
    INSERT INTO companies (name, ticker, country) VALUES ('Example AG', 'EXA', 'DE');
    INSERT INTO earnings_events (company_id, period, report_at, eps_basis, currency)
    VALUES (1, '2027-Q1', now() + interval '1 day', 'ifrs', 'EUR');
    INSERT INTO lineups (name) VALUES ('Test');
    INSERT INTO lineup_agents (lineup_id, position, role, model)
    VALUES (1, 1, 'judge', 'fake:steady');
    INSERT INTO runs (event_id, lineup_id, status, budget_usd, eps_basis, currency, started_at)
    SELECT 1, 1, 'done', 1, 'ifrs', 'EUR', now() FROM generate_series(1, 2);
    INSERT INTO run_agents (run_id, agent_id, state) VALUES (1, 1, 'done');
    INSERT INTO agent_calls (run_id, agent_id, prompt_version, reserved_usd)
    VALUES (1, 1, '1', 0), (1, 1, '1', 0)
"""


def test_runs_from_before_0003_get_their_prompt_version(server: URL) -> None:
    name = f"stockme_test_{uuid.uuid4().hex[:12]}"
    run_on_server(server, f"CREATE DATABASE {name}")
    engine = create_engine(server.set(database=name))
    try:
        migrate(server.set(database=name), "0002")
        with engine.begin() as connection:
            for statement in IN_USE.split(";\n"):
                connection.execute(text(statement))
        migrate(server.set(database=name), "0003")

        with engine.connect() as connection:
            versions = connection.execute(text("SELECT prompt_version FROM runs ORDER BY id"))
            assert list(versions.scalars()) == ["1", None]
            connection.commit()
            # The trigger is back, also against a session that switches ordinary ones off.
            connection.execute(text("SET session_replication_role = replica"))
            with pytest.raises(DBAPIError) as caught:
                connection.execute(text("UPDATE runs SET prompt_version = '0'"))
            assert error_code(caught.value) == ROW_NEVER_CHANGES
    finally:
        engine.dispose()
        run_on_server(server, f"DROP DATABASE {name} WITH (FORCE)")


def test_events_from_before_0006_keep_what_was_entered(server: URL) -> None:
    name = f"stockme_test_{uuid.uuid4().hex[:12]}"
    run_on_server(server, f"CREATE DATABASE {name}")
    engine = create_engine(server.set(database=name))
    try:
        migrate(server.set(database=name), "0005")
        with engine.begin() as connection:
            for statement in IN_USE.split(";\n"):
                connection.execute(text(statement))
            connection.execute(
                text(
                    "INSERT INTO earnings_events "
                    "(company_id, period, report_at, eps_estimate, eps_basis, currency) VALUES "
                    "(1, '2027-Q2', now(), 1.45, 'ifrs', 'EUR'), "
                    "(1, '2027-Q3', now(), 'NaN', 'ifrs', 'EUR')"
                )
            )
        migrate(server.set(database=name), "0006")
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT eps_estimate::text, report_at_follows_source, "
                    "eps_estimate_follows_source FROM earnings_events ORDER BY period"
                )
            )
            assert [tuple(row) for row in rows] == [
                (None, False, True),
                ("1.4500", False, False),
                (None, False, True),
            ]
    finally:
        engine.dispose()
        run_on_server(server, f"DROP DATABASE {name} WITH (FORCE)")
