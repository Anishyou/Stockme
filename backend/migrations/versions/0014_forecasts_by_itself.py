"""Forecasts that start by themselves: the two switches, the runs, and what was in the way."""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

FUNCTIONS = """
CREATE FUNCTION date_forecast_switch() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF NEW.is_on AND NEW.at_most_usd IS NULL AND EXISTS (
        SELECT FROM lineup_agents WHERE lineup_id IN (NEW.lineup_id, NEW.alone_id)
        AND model NOT LIKE 'fake:%'
    ) THEN
        RAISE EXCEPTION 'A team that costs money needs an amount that the owner agreed to'
            USING ERRCODE = 'SM442';
    END IF;
    NEW.set_at := clock_timestamp();
    RETURN NEW;
END $$;

CREATE FUNCTION check_run_by_itself() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    switch forecast_switches;
BEGIN
    SELECT f.* INTO switch FROM forecast_switches f JOIN subjects s ON s.kind = f.kind
    WHERE s.id = NEW.event_id ORDER BY f.id DESC LIMIT 1;
    IF switch.is_on IS NOT TRUE
        OR NEW.lineup_id NOT IN (switch.lineup_id, coalesce(switch.alone_id, switch.lineup_id))
        OR NEW.budget_usd > switch.at_most_usd
    THEN
        RAISE EXCEPTION 'A run only starts by itself with a team and an amount that are switched on'
            USING ERRCODE = 'SM441';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION date_start_note() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    NEW.noted_at := clock_timestamp();
    RETURN NEW;
END $$;
"""

NEVER = "BEFORE UPDATE OR DELETE OR TRUNCATE"
# Table, trigger, when, for each what, function. refuse_change is from 0002.
TRIGGERS = [
    ("forecast_switches", "set_at", "BEFORE INSERT", "ROW", "date_forecast_switch"),
    ("forecast_switches", "never_change", NEVER, "STATEMENT", "refuse_change"),
    ("start_notes", "noted_at", "BEFORE INSERT", "ROW", "date_start_note"),
    ("start_notes", "never_change", NEVER, "STATEMENT", "refuse_change"),
    ("runs", "by_itself", "BEFORE INSERT", "ROW WHEN (NEW.by_itself)", "check_run_by_itself"),
]

REASONS = (
    "no_estimate",
    "nothing_to_read",
    "no_close",
    "no_key",
    "no_budget",
    "budget_too_low",
    "dearer",
    "no_price",
    "reported",
    "moved",
    "other",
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
        "forecast_switches",
        sa.Column("id", sa.Integer, sa.Identity(always=True), primary_key=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("is_on", sa.Boolean, nullable=False),
        sa.Column("lineup_id", sa.Integer, sa.ForeignKey("lineups.id"), nullable=False),
        sa.Column("alone_id", sa.Integer, sa.ForeignKey("lineups.id")),
        sa.Column("at_most_usd", sa.Numeric(10, 2)),
        moment("set_at"),
        one_of("kind", ("earnings", "price")),
        sa.CheckConstraint(
            "at_most_usd IS NULL OR (is_on AND at_most_usd >= 0)", name="at_most_usd"
        ),
    )

    op.add_column(
        "runs", sa.Column("by_itself", sa.Boolean, server_default=sa.false(), nullable=False)
    )
    # Two loops at once, a restart or a failure cannot start the same twice.
    op.create_index(
        "uq_runs_by_itself",
        "runs",
        ["event_id", "lineup_id"],
        unique=True,
        postgresql_where=sa.text("by_itself"),
    )
    # One at a time, so that a start by hand finds room.
    op.create_index(
        "uq_runs_by_itself_running",
        "runs",
        ["by_itself"],
        unique=True,
        postgresql_where=sa.text("by_itself AND status = 'running'"),
    )

    op.create_table(
        "start_notes",
        sa.Column("id", sa.Integer, sa.Identity(always=True), primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("lineup_id", sa.Integer, sa.ForeignKey("lineups.id"), nullable=False),
        sa.Column("event_id", sa.Integer, sa.ForeignKey("earnings_events.id")),
        sa.Column("week", sa.Date),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("agree_usd", sa.Numeric(10, 2)),
        moment("noted_at"),
        one_of("reason", REASONS),
        sa.CheckConstraint("num_nonnulls(event_id, week) = 1", name="about"),
    )
    op.create_index("ix_start_notes_company_id", "start_notes", ["company_id"])

    op.execute(FUNCTIONS)
    for table, name, when, level, function in TRIGGERS:
        op.execute(
            f"CREATE TRIGGER {table}_{name} {when} ON {table} "
            f"FOR EACH {level} EXECUTE FUNCTION {function}()"
        )
        # ALWAYS: also in replica mode, as in 0002.
        op.execute(f"ALTER TABLE {table} ENABLE ALWAYS TRIGGER {table}_{name}")
