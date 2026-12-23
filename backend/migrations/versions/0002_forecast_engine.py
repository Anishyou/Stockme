"""Lineups, runs and locked forecasts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# The functions name their search path. Without it, a temporary table called
# "earnings_events" would be read in place of the real one.
FUNCTIONS = """
CREATE FUNCTION refuse_change() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    RAISE EXCEPTION '% refused: the rows in % stay as they are', TG_OP, TG_TABLE_NAME
        USING ERRCODE = 'SM003';
END $$;

CREATE FUNCTION lock_forecast() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    due timestamptz;
BEGIN
    -- The share lock makes a change of the report time wait until this commits.
    SELECT e.report_at INTO due
    FROM runs r JOIN earnings_events e ON e.id = r.event_id
    WHERE r.id = NEW.run_id AND e.id = NEW.event_id
    FOR SHARE OF e;
    IF due IS NULL OR NEW.report_at IS DISTINCT FROM due THEN
        RAISE EXCEPTION 'A forecast must carry the event and report time of its run'
            USING ERRCODE = 'SM004';
    END IF;
    NEW.locked_at := clock_timestamp();
    IF NEW.locked_at >= due THEN
        RAISE EXCEPTION 'The report time has passed' USING ERRCODE = 'SM001';
    END IF;
    RETURN NEW;
END $$;

-- Runs at commit, so that an ordinary transaction cannot write several forecasts
-- early, wait for the result and commit only the right one. It does not stop
-- somebody with raw SQL access who asks for this check right away with
-- SET CONSTRAINTS ... IMMEDIATE and then waits: Postgres has no later moment to
-- check. Against that, only a digest published before the report is a proof.
CREATE FUNCTION confirm_forecast_in_time() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF clock_timestamp() >= NEW.report_at THEN
        RAISE EXCEPTION 'The report time has passed' USING ERRCODE = 'SM001';
    END IF;
    RETURN NULL;
END $$;

-- A vote belongs to the transaction that wrote its forecast, so a locked panel
-- cannot grow. xmin is the transaction that inserted a row.
CREATE FUNCTION refuse_late_vote() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM forecasts
        WHERE id = NEW.forecast_id AND xmin = pg_current_xact_id()::xid
    ) THEN
        RAISE EXCEPTION 'This forecast is locked, so it takes no more votes'
            USING ERRCODE = 'SM003';
    END IF;
    RETURN NEW;
END $$;

-- The same for a saved lineup.
CREATE FUNCTION refuse_late_agent() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM lineups
        WHERE id = NEW.lineup_id AND xmin = pg_current_xact_id()::xid
    ) THEN
        RAISE EXCEPTION 'This lineup is saved, so it takes no more agents'
            USING ERRCODE = 'SM003';
    END IF;
    RETURN NEW;
END $$;

-- A run moves on, but what it was asked to do stays. Columns that are added
-- later are kept too, unless they are named here.
CREATE FUNCTION keep_run_terms() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    moving text[] := '{status,error,finished_at}';
BEGIN
    IF to_jsonb(NEW) - moving <> to_jsonb(OLD) - moving THEN
        RAISE EXCEPTION 'Only the status, error and end of a run can change'
            USING ERRCODE = 'SM003';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION protect_event() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT EXISTS (SELECT FROM runs WHERE event_id = OLD.id) THEN
        RETURN coalesce(NEW, OLD);
    END IF;
    IF TG_OP = 'DELETE'
        OR (NEW.id, NEW.company_id, NEW.period) IS DISTINCT FROM
           (OLD.id, OLD.company_id, OLD.period)
    THEN
        RAISE EXCEPTION 'Agents have worked on this event, so its company and period stay'
            USING ERRCODE = 'SM003';
    END IF;
    -- Once the time has passed, the result may be known. Moving the event back
    -- into the future would let a run that knows it leave a forecast.
    IF OLD.report_at <= clock_timestamp() AND NEW.report_at > clock_timestamp() THEN
        RAISE EXCEPTION 'The report time has passed, so it cannot move into the future'
            USING ERRCODE = 'SM002';
    END IF;
    RETURN NEW;
END $$;

-- Name and ticker may change, as they do in life. Each forecast's statement
-- holds the ones it was made for.
CREATE FUNCTION protect_company() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF (TG_OP = 'DELETE' OR NEW.id <> OLD.id) AND EXISTS (
        SELECT FROM runs r JOIN earnings_events e ON e.id = r.event_id
        WHERE e.company_id = OLD.id
    ) THEN
        RAISE EXCEPTION 'Agents have worked on this company, so it stays'
            USING ERRCODE = 'SM003';
    END IF;
    RETURN coalesce(NEW, OLD);
END $$;
"""

# Table, name, moment, level, function.
TRIGGERS = [
    ("forecasts", "in_time", "BEFORE INSERT", "ROW", "lock_forecast"),
    ("forecasts", "in_time_at_commit", "AFTER INSERT", "ROW", "confirm_forecast_in_time"),
    ("votes", "with_forecast", "BEFORE INSERT", "ROW", "refuse_late_vote"),
    ("lineup_agents", "with_lineup", "BEFORE INSERT", "ROW", "refuse_late_agent"),
    ("runs", "keep_terms", "BEFORE UPDATE", "ROW", "keep_run_terms"),
    ("earnings_events", "protect", "BEFORE UPDATE OR DELETE", "ROW", "protect_event"),
    ("companies", "protect", "BEFORE UPDATE OR DELETE", "ROW", "protect_company"),
    *(
        (table, "never_change", "BEFORE UPDATE OR DELETE OR TRUNCATE", "STATEMENT", "refuse_change")
        for table in ("forecasts", "votes", "lineups", "lineup_agents", "run_documents")
    ),
    # Foreign keys alone do not protect these: they are off in replica mode.
    *(
        (table, "never_leave", "BEFORE DELETE OR TRUNCATE", "STATEMENT", "refuse_change")
        for table in ("runs", "run_agents", "agent_calls")
    ),
]


def moment(name, **options):
    return sa.Column(name, sa.DateTime(timezone=True), **options)


def upgrade() -> None:
    op.create_table(
        "lineups",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        moment("created_at", server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "lineup_agents",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("lineup_id", sa.Integer, sa.ForeignKey("lineups.id"), nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.UniqueConstraint("lineup_id", "position", name="uq_lineup_agents_lineup_position"),
        sa.CheckConstraint(
            "role IN ('filings', 'news', 'numbers', 'bull', 'bear', 'judge')", name="role"
        ),
    )
    op.create_table(
        "runs",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("event_id", sa.Integer, sa.ForeignKey("earnings_events.id"), nullable=False),
        sa.Column("lineup_id", sa.Integer, sa.ForeignKey("lineups.id"), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("error", sa.Text),
        sa.Column("budget_usd", sa.Numeric(14, 8), nullable=False),
        sa.Column("eps_estimate", sa.Numeric(14, 4)),
        sa.Column("eps_basis", sa.String(10), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        moment("started_at", nullable=False),
        moment("finished_at"),
        sa.CheckConstraint("status IN ('running', 'done', 'failed', 'cancelled')", name="status"),
    )
    op.create_index("ix_runs_event_id", "runs", ["event_id"])
    op.create_table(
        "run_documents",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("run_id", sa.Integer, sa.ForeignKey("runs.id"), nullable=False),
        sa.Column("name", sa.String(12), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("url", sa.Text, nullable=False),
        moment("published_at", nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.UniqueConstraint("run_id", "name", name="uq_run_documents_run_name"),
    )
    op.create_table(
        "run_agents",
        sa.Column("run_id", sa.Integer, sa.ForeignKey("runs.id"), primary_key=True),
        sa.Column("agent_id", sa.Integer, sa.ForeignKey("lineup_agents.id"), primary_key=True),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("claims", JSONB, server_default=sa.text("'[]'"), nullable=False),
        sa.Column("claims_dropped", sa.Integer, server_default=sa.text("0"), nullable=False),
        sa.Column("reason", sa.Text),
        sa.CheckConstraint(
            "state IN ('waiting', 'working', 'done', 'failed', 'stopped')", name="state"
        ),
    )
    op.create_table(
        "agent_calls",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("run_id", sa.Integer, nullable=False),
        sa.Column("agent_id", sa.Integer, nullable=False),
        sa.Column("prompt_version", sa.String(20), nullable=False),
        moment("started_at", server_default=sa.func.clock_timestamp(), nullable=False),
        sa.Column("duration_ms", sa.Integer),
        sa.Column("output", sa.Text),
        sa.Column("error", sa.Text),
        sa.Column("reserved_usd", sa.Numeric(14, 8), nullable=False),
        sa.Column("cost_usd", sa.Numeric(14, 8)),
        sa.Column("cost_known", sa.Boolean),
        sa.ForeignKeyConstraint(
            ["run_id", "agent_id"],
            ["run_agents.run_id", "run_agents.agent_id"],
            name="fk_agent_calls_run_agent",
        ),
    )
    op.create_index("ix_agent_calls_run_agent", "agent_calls", ["run_id", "agent_id"])
    op.create_table(
        "forecasts",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("run_id", sa.Integer, sa.ForeignKey("runs.id"), nullable=False),
        sa.Column("event_id", sa.Integer, sa.ForeignKey("earnings_events.id"), nullable=False),
        sa.Column("question", sa.String(20), nullable=False),
        sa.Column("median", sa.Numeric(7, 6), nullable=False),
        sa.Column("geometric_mean", sa.Numeric(7, 6), nullable=False),
        sa.Column("mean", sa.Numeric(7, 6), nullable=False),
        sa.Column("eps_estimate", sa.Numeric(14, 4)),
        sa.Column("eps_basis", sa.String(10), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        moment("report_at", nullable=False),
        moment("locked_at", server_default=sa.func.clock_timestamp(), nullable=False),
        sa.Column("statement", sa.Text, nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.UniqueConstraint("run_id", "question", name="uq_forecasts_run_question"),
        sa.CheckConstraint("question IN ('eps_beat', 'beats_index')", name="question"),
        sa.CheckConstraint("question <> 'eps_beat' OR eps_estimate IS NOT NULL", name="estimate"),
        sa.CheckConstraint(
            "digest = encode(sha256(convert_to(statement, 'UTF8')), 'hex')", name="digest"
        ),
    )
    op.create_index("ix_forecasts_event_id", "forecasts", ["event_id"])
    op.create_table(
        "votes",
        sa.Column("forecast_id", sa.Integer, sa.ForeignKey("forecasts.id"), primary_key=True),
        sa.Column("agent_id", sa.Integer, sa.ForeignKey("lineup_agents.id"), primary_key=True),
        sa.Column("yes", sa.Numeric(7, 6), nullable=False),
        sa.Column("no", sa.Numeric(7, 6), nullable=False),
        sa.Column("probability", sa.Numeric(7, 6), nullable=False),
    )

    op.execute(FUNCTIONS)
    for table, name, when, level, function in TRIGGERS:
        at_commit = name.endswith("at_commit")
        kind = "CONSTRAINT TRIGGER" if at_commit else "TRIGGER"
        deferred = "DEFERRABLE INITIALLY DEFERRED" if at_commit else ""
        op.execute(
            f"CREATE {kind} {table}_{name} {when} ON {table} {deferred} "
            f"FOR EACH {level} EXECUTE FUNCTION {function}()"
        )
        # ALWAYS: also when a session sets session_replication_role to "replica",
        # which switches ordinary triggers off.
        op.execute(f"ALTER TABLE {table} ENABLE ALWAYS TRIGGER {table}_{name}")
