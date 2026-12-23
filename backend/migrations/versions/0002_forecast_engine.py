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
    RAISE EXCEPTION '% refused: rows in % can never change', TG_OP, TG_TABLE_NAME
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

-- Runs at commit. Otherwise several forecasts could wait in open transactions
-- until the result is known, and only the right one be committed.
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

-- Once the time has passed, the result may be known. Moving the event back into
-- the future would let a run that knows it leave a forecast.
CREATE FUNCTION keep_report_passed() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF OLD.report_at <= clock_timestamp() AND NEW.report_at > clock_timestamp()
        AND EXISTS (SELECT FROM runs WHERE event_id = OLD.id)
    THEN
        RAISE EXCEPTION 'The report time has passed, so it cannot move into the future'
            USING ERRCODE = 'SM002';
    END IF;
    RETURN NEW;
END $$;
"""

TRIGGERS = [
    ("TRIGGER", "in_time", "BEFORE INSERT", "forecasts", "ROW", "lock_forecast"),
    (
        "CONSTRAINT TRIGGER",
        "in_time_at_commit",
        "AFTER INSERT",
        "forecasts",
        "ROW",
        "confirm_forecast_in_time",
    ),
    ("TRIGGER", "with_forecast", "BEFORE INSERT", "votes", "ROW", "refuse_late_vote"),
    ("TRIGGER", "stay_passed", "BEFORE UPDATE", "earnings_events", "ROW", "keep_report_passed"),
    *(
        (
            "TRIGGER",
            "never_change",
            "BEFORE UPDATE OR DELETE OR TRUNCATE",
            table,
            "STATEMENT",
            "refuse_change",
        )
        for table in ("forecasts", "votes", "lineups", "lineup_agents")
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
    for kind, name, when, table, level, function in TRIGGERS:
        deferred = "DEFERRABLE INITIALLY DEFERRED" if kind == "CONSTRAINT TRIGGER" else ""
        op.execute(
            f"CREATE {kind} {table}_{name} {when} ON {table} {deferred} "
            f"FOR EACH {level} EXECUTE FUNCTION {function}()"
        )
        # ALWAYS: also when a session sets session_replication_role to "replica",
        # which switches ordinary triggers off.
        op.execute(f"ALTER TABLE {table} ENABLE ALWAYS TRIGGER {table}_{name}")
