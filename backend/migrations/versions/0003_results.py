"""What really happened after a report."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

FUNCTIONS = """
CREATE FUNCTION record_result() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    event earnings_events%ROWTYPE;
    latest results%ROWTYPE;
BEGIN
    -- Changes nothing, but makes others wait: a second result for this event, and
    -- a new report time. Unlike a plain lock, it also fails a transaction that
    -- still looks at the state before this result (REPEATABLE READ).
    UPDATE earnings_events SET report_at = report_at
    WHERE id = NEW.event_id RETURNING * INTO event;
    IF event.id IS NULL THEN
        RAISE EXCEPTION 'There is no event %', NEW.event_id USING ERRCODE = '23503';
    END IF;
    -- Read after the wait, so that the times follow the order of the numbers.
    NEW.recorded_at := clock_timestamp();
    IF NEW.recorded_at < event.report_at THEN
        RAISE EXCEPTION 'The report time has not passed yet' USING ERRCODE = 'SM051';
    END IF;

    SELECT * INTO latest FROM results
    WHERE event_id = NEW.event_id AND question = NEW.question
    ORDER BY number DESC LIMIT 1;
    IF latest.id IS NOT NULL AND NEW.reason IS NULL THEN
        RAISE EXCEPTION 'There is a result already. A correction needs a reason'
            USING ERRCODE = 'SM052';
    ELSIF latest.id IS NULL AND NEW.reason IS NOT NULL THEN
        RAISE EXCEPTION 'There is no result to correct yet' USING ERRCODE = 'SM053';
    END IF;

    NEW.number := coalesce(latest.number, 0) + 1;
    -- A correction is about the same index, even if the company has moved since.
    IF NEW.question = 'beats_index' AND latest.id IS NOT NULL THEN
        NEW.index_name := latest.index_name;
    END IF;
    -- The base rate is asked about the estimate of the moment when the first result
    -- was recorded. Corrections carry it on, whatever the event says by then.
    IF NEW.question <> 'eps_beat' THEN
        NEW.event_eps_estimate := NULL;
        NEW.event_eps_basis := NULL;
        NEW.event_currency := NULL;
    ELSIF latest.id IS NULL THEN
        IF event.eps_estimate = 'NaN' THEN
            RAISE EXCEPTION 'The estimate of the event is not a number'
                USING ERRCODE = 'SM054';
        END IF;
        NEW.event_eps_estimate := event.eps_estimate;
        NEW.event_eps_basis := event.eps_basis;
        NEW.event_currency := event.currency;
    ELSE
        NEW.event_eps_estimate := latest.event_eps_estimate;
        NEW.event_eps_basis := latest.event_eps_basis;
        NEW.event_currency := latest.event_currency;
    END IF;
    RETURN NEW;
END $$;

-- As in 0002, but a result protects an event as much as a run does.
CREATE OR REPLACE FUNCTION protect_event() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT EXISTS (SELECT FROM runs WHERE event_id = OLD.id)
        AND NOT EXISTS (SELECT FROM results WHERE event_id = OLD.id)
    THEN
        RETURN coalesce(NEW, OLD);
    END IF;
    IF TG_OP = 'DELETE'
        OR (NEW.id, NEW.company_id, NEW.period) IS DISTINCT FROM
           (OLD.id, OLD.company_id, OLD.period)
    THEN
        RAISE EXCEPTION 'This event has runs or results, so its company and period stay'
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

CREATE OR REPLACE FUNCTION protect_company() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF (TG_OP = 'DELETE' OR NEW.id <> OLD.id) AND EXISTS (
        SELECT FROM earnings_events e
        WHERE e.company_id = OLD.id AND (
            EXISTS (SELECT FROM runs WHERE event_id = e.id)
            OR EXISTS (SELECT FROM results WHERE event_id = e.id)
        )
    ) THEN
        RAISE EXCEPTION 'This company has runs or results, so it stays'
            USING ERRCODE = 'SM003';
    END IF;
    RETURN coalesce(NEW, OLD);
END $$;
"""

# Name, moment, level, function.
TRIGGERS = [
    ("record", "BEFORE INSERT", "ROW", "record_result"),
    ("never_change", "BEFORE UPDATE OR DELETE OR TRUNCATE", "STATEMENT", "refuse_change"),
]


def add_prompt_version() -> None:
    """Puts the prompt version where it is protected. Rows in agent_calls can be added and
    changed, so a forecast could move to another version once its result is known."""
    op.add_column("runs", sa.Column("prompt_version", sa.String(20)))
    # The trigger refuses every change of a run's terms, this one included. The new
    # column has locked the table, so nobody else can use the gap.
    op.execute("ALTER TABLE runs DISABLE TRIGGER runs_keep_terms")
    op.execute(
        "UPDATE runs SET prompt_version = "
        "(SELECT min(prompt_version) FROM agent_calls WHERE run_id = runs.id)"
    )
    op.execute("ALTER TABLE runs ENABLE ALWAYS TRIGGER runs_keep_terms")


def upgrade() -> None:
    add_prompt_version()
    op.create_table(
        "results",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("event_id", sa.Integer, sa.ForeignKey("earnings_events.id"), nullable=False),
        sa.Column("question", sa.String(20), nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("reported_eps", sa.Numeric(14, 4)),
        sa.Column("eps_basis", sa.String(10)),
        sa.Column("currency", sa.String(3)),
        sa.Column("share_change_pct", sa.Numeric(10, 4)),
        sa.Column("index_change_pct", sa.Numeric(10, 4)),
        sa.Column("index_name", sa.String(20)),
        sa.Column("event_eps_estimate", sa.Numeric(14, 4)),
        sa.Column("event_eps_basis", sa.String(10)),
        sa.Column("event_currency", sa.String(3)),
        sa.Column("source_url", sa.Text, nullable=False),
        sa.Column("reason", sa.Text),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "event_id", "question", "number", name="uq_results_event_question_number"
        ),
        sa.CheckConstraint("question IN ('eps_beat', 'beats_index')", name="question"),
        sa.CheckConstraint("eps_basis IN ('gaap', 'ifrs', 'adjusted')", name="eps_basis"),
        sa.CheckConstraint(
            "CASE question WHEN 'eps_beat' "
            "THEN num_nulls(reported_eps, eps_basis, currency) = 0 "
            "AND num_nonnulls(share_change_pct, index_change_pct, index_name) = 0 "
            "ELSE num_nulls(share_change_pct, index_change_pct, index_name) = 0 "
            "AND num_nonnulls(reported_eps, eps_basis, currency) = 0 END",
            name="facts",
        ),
        # Postgres stores NaN in any numeric column, but nothing can be compared with it.
        sa.CheckConstraint(
            "'NaN' NOT IN (reported_eps, share_change_pct, index_change_pct, event_eps_estimate)",
            name="numbers",
        ),
        sa.CheckConstraint("(number = 1) = (reason IS NULL)", name="reason"),
    )

    op.execute(FUNCTIONS)
    for name, when, level, function in TRIGGERS:
        op.execute(
            f"CREATE TRIGGER results_{name} {when} ON results "
            f"FOR EACH {level} EXECUTE FUNCTION {function}()"
        )
        # ALWAYS: see migration 0002.
        op.execute(f"ALTER TABLE results ENABLE ALWAYS TRIGGER results_{name}")
