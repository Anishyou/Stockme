"""Looking back after a result: the explanations, what they cost, and what the owner decided."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

FUNCTIONS = """
CREATE FUNCTION begin_look_back() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF NEW.status <> 'running' OR NOT EXISTS (
        SELECT FROM forecasts f WHERE f.id = NEW.forecast_id AND CASE
            WHEN NEW.result_id IS NULL THEN f.question = 'closes_above' AND EXISTS (
                SELECT FROM price_results p
                WHERE p.id = NEW.price_result_id AND p.question_id = f.event_id)
            ELSE EXISTS (
                SELECT FROM results r WHERE r.id = NEW.result_id
                AND r.event_id = f.event_id AND r.question = f.question)
            END
    ) THEN
        RAISE EXCEPTION 'A look back starts open and is about a result of its own forecast'
            USING ERRCODE = 'SM241';
    END IF;
    NEW.started_at := clock_timestamp();
    RETURN NEW;
END $$;

CREATE FUNCTION end_look_back() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    moving text[] := '{status,error,finished_at,explanation,cause,points,points_dropped,'
        'idea_change,idea_agent,idea_effect}';
BEGIN
    IF OLD.status <> 'running' OR to_jsonb(NEW) - moving <> to_jsonb(OLD) - moving THEN
        RAISE EXCEPTION 'A look back can only end, and then it stays as it is'
            USING ERRCODE = 'SM003';
    END IF;
    NEW.finished_at := CASE WHEN NEW.status <> 'running' THEN clock_timestamp() END;
    RETURN NEW;
END $$;

CREATE FUNCTION date_look_back_call() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    NEW.started_at := clock_timestamp();
    RETURN NEW;
END $$;

CREATE FUNCTION close_look_back_call() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    moving text[] := '{duration_ms,output,error,cost_usd,cost_known}';
BEGIN
    IF OLD.cost_usd IS NOT NULL OR to_jsonb(NEW) - moving <> to_jsonb(OLD) - moving THEN
        RAISE EXCEPTION 'A call can only be closed, and then it stays as it is'
            USING ERRCODE = 'SM003';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION date_look_back_switch() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    NEW.set_at := clock_timestamp();
    RETURN NEW;
END $$;

CREATE FUNCTION date_idea_decision() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM look_backs WHERE id = NEW.look_back_id AND idea_change IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'This look back has no idea to decide about' USING ERRCODE = 'SM242';
    END IF;
    NEW.decided_at := clock_timestamp();
    RETURN NEW;
END $$;
"""

# Table, trigger, when, for each what, function. refuse_change is from 0002.
TRIGGERS = [
    ("look_backs", "begin", "BEFORE INSERT", "ROW", "begin_look_back"),
    ("look_backs", "end", "BEFORE UPDATE", "ROW", "end_look_back"),
    ("look_backs", "stay", "BEFORE DELETE OR TRUNCATE", "STATEMENT", "refuse_change"),
    ("look_back_calls", "started_at", "BEFORE INSERT", "ROW", "date_look_back_call"),
    ("look_back_calls", "close", "BEFORE UPDATE", "ROW", "close_look_back_call"),
    ("look_back_calls", "stay", "BEFORE DELETE OR TRUNCATE", "STATEMENT", "refuse_change"),
    ("look_back_switches", "set_at", "BEFORE INSERT", "ROW", "date_look_back_switch"),
    (
        "look_back_switches",
        "never_change",
        "BEFORE UPDATE OR DELETE OR TRUNCATE",
        "STATEMENT",
        "refuse_change",
    ),
    ("idea_decisions", "decided_at", "BEFORE INSERT", "ROW", "date_idea_decision"),
    (
        "idea_decisions",
        "never_change",
        "BEFORE UPDATE OR DELETE OR TRUNCATE",
        "STATEMENT",
        "refuse_change",
    ),
]

CAUSES = (
    "not_knowable",
    "nothing_missed",
    "overlooked",
    "weighed_wrongly",
    "wrong_facts",
    "not_among_documents",
    "too_sure",
    "arguments_held",
    "right_by_luck",
    "something_else",
)


def one_of(column: str, values: tuple[str, ...]) -> sa.CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return sa.CheckConstraint(f"{column} IN ({allowed})", name=column)


def moment(name: str) -> sa.Column[sa.DateTime]:
    """Set by a trigger from the database's clock, whatever the insert says."""
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.func.clock_timestamp(),
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "look_backs",
        sa.Column("id", sa.Integer, sa.Identity(always=True), primary_key=True),
        sa.Column("forecast_id", sa.Integer, sa.ForeignKey("forecasts.id"), nullable=False),
        # No foreign keys: begin_look_back looks each up, and results can never be removed. A key
        # would answer a TRUNCATE of the results before their own trigger does.
        sa.Column("result_id", sa.Integer),
        sa.Column("price_result_id", sa.Integer),
        sa.Column("by_itself", sa.Boolean, nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("prompt_version", sa.String(20), nullable=False),
        sa.Column("limit_usd", sa.Numeric(14, 8), nullable=False),
        sa.Column("call", sa.String(10), nullable=False),
        sa.Column("later_documents", sa.Integer, nullable=False),
        sa.Column("day_was_over", sa.Boolean, nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("error", sa.Text),
        sa.Column("explanation", sa.Text),
        sa.Column("cause", sa.String(20)),
        sa.Column("points", JSONB, server_default=sa.text("'[]'"), nullable=False),
        sa.Column("points_dropped", sa.Integer, server_default=sa.text("0"), nullable=False),
        sa.Column("idea_change", sa.Text),
        sa.Column("idea_agent", sa.String(20)),
        sa.Column("idea_effect", sa.Text),
        moment("started_at"),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("num_nonnulls(result_id, price_result_id) = 1", name="result"),
        one_of("call", ("right", "wrong", "no_call")),
        one_of("status", ("running", "done", "failed")),
        one_of("cause", CAUSES),
        sa.CheckConstraint("limit_usd >= 0", name="limit_usd"),
        sa.CheckConstraint("(status = 'running') = (finished_at IS NULL)", name="finished_at"),
        sa.CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="error"),
        sa.CheckConstraint(
            "num_nonnulls(explanation, cause) = CASE status WHEN 'done' THEN 2 ELSE 0 END",
            name="explanation",
        ),
        sa.CheckConstraint(
            "num_nonnulls(idea_change, idea_agent, idea_effect) = 0 OR (call = 'wrong' "
            "AND status = 'done' AND num_nulls(idea_change, idea_agent, idea_effect) = 0)",
            name="idea",
        ),
    )
    op.create_index("ix_look_backs_forecast_id", "look_backs", ["forecast_id"])
    # Two buttons at once, or a button while the loop starts: the second one is refused.
    running = sa.text("status = 'running'")
    op.create_index(
        "uq_look_backs_running",
        "look_backs",
        ["forecast_id"],
        unique=True,
        postgresql_where=running,
    )
    # A fault cannot spend money again and again.
    for column in ("result_id", "price_result_id"):
        op.create_index(
            f"uq_look_backs_by_itself_{column}",
            "look_backs",
            [column],
            unique=True,
            postgresql_where=sa.text("by_itself"),
        )

    op.create_table(
        "look_back_calls",
        sa.Column("id", sa.Integer, sa.Identity(always=True), primary_key=True),
        sa.Column("look_back_id", sa.Integer, sa.ForeignKey("look_backs.id"), nullable=False),
        moment("started_at"),
        sa.Column("duration_ms", sa.Integer),
        sa.Column("output", sa.Text),
        sa.Column("error", sa.Text),
        sa.Column("reserved_usd", sa.Numeric(14, 8), nullable=False),
        sa.Column("cost_usd", sa.Numeric(14, 8)),
        sa.Column("cost_known", sa.Boolean),
    )
    op.create_index("ix_look_back_calls_look_back_id", "look_back_calls", ["look_back_id"])

    op.create_table(
        "look_back_switches",
        sa.Column("id", sa.Integer, sa.Identity(always=True), primary_key=True),
        sa.Column("is_on", sa.Boolean, nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("at_most_usd", sa.Numeric(10, 2)),
        moment("set_at"),
        sa.CheckConstraint(
            "is_on = (at_most_usd IS NOT NULL) AND (at_most_usd IS NULL OR at_most_usd >= 0)",
            name="at_most_usd",
        ),
    )

    op.create_table(
        "idea_decisions",
        sa.Column("id", sa.Integer, sa.Identity(always=True), primary_key=True),
        sa.Column("look_back_id", sa.Integer, sa.ForeignKey("look_backs.id"), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),
        moment("decided_at"),
        one_of("decision", ("worth_testing", "dropped", "undecided")),
    )
    op.create_index("ix_idea_decisions_look_back_id", "idea_decisions", ["look_back_id"])

    op.execute(FUNCTIONS)
    for table, name, when, level, function in TRIGGERS:
        op.execute(
            f"CREATE TRIGGER {table}_{name} {when} ON {table} "
            f"FOR EACH {level} EXECUTE FUNCTION {function}()"
        )
        # ALWAYS: also in replica mode, as in 0002.
        op.execute(f"ALTER TABLE {table} ENABLE ALWAYS TRIGGER {table}_{name}")
