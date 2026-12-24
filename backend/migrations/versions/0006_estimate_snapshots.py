"""What the earnings calendar said on each day, and which values of an event follow it."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

FUNCTION = """
CREATE FUNCTION date_estimate_snapshot() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    NEW.taken_at := clock_timestamp();
    NEW.day := (NEW.taken_at AT TIME ZONE 'UTC')::date;
    SELECT coalesce(max(number), 0) + 1 INTO NEW.number FROM estimate_snapshots
    WHERE (company_id, source, period, day)
        = (NEW.company_id, NEW.source, NEW.period, NEW.day);
    RETURN NEW;
END $$;
"""

# Name, moment, level, function. refuse_change() is from migration 0002.
TRIGGERS = [
    ("date", "BEFORE INSERT", "ROW", "date_estimate_snapshot"),
    ("never_change", "BEFORE UPDATE OR DELETE OR TRUNCATE", "STATEMENT", "refuse_change"),
]


def upgrade() -> None:
    op.create_table(
        "estimate_snapshots",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("period", sa.String(7), nullable=False),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column(
            "taken_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.Column("report_date", sa.Date, nullable=False),
        sa.Column("hour", sa.String(3)),
        # Without a fixed number of places, so that nothing is rounded.
        sa.Column("eps_estimate", sa.Numeric),
        sa.Column("eps_actual", sa.Numeric),
        sa.Column("revenue_estimate", sa.Numeric),
        sa.Column("revenue_actual", sa.Numeric),
        sa.UniqueConstraint(
            "company_id", "source", "period", "day", "number", name="uq_estimate_snapshots_number"
        ),
        sa.CheckConstraint("hour IN ('bmo', 'amc', 'dmh')", name="hour"),
        *(
            sa.CheckConstraint(
                f"'{value}' NOT IN (eps_estimate, eps_actual, revenue_estimate, revenue_actual)",
                name=name,
            )
            for name, value in (
                ("nan", "NaN"),
                ("infinity", "Infinity"),
                ("minus_infinity", "-Infinity"),
            )
        ),
    )
    op.execute(FUNCTION)
    for name, when, level, function in TRIGGERS:
        trigger = f"estimate_snapshots_{name}"
        op.execute(
            f"CREATE TRIGGER {trigger} {when} ON estimate_snapshots "
            f"FOR EACH {level} EXECUTE FUNCTION {function}()"
        )
        # ALWAYS: see migration 0002.
        op.execute(f"ALTER TABLE estimate_snapshots ENABLE ALWAYS TRIGGER {trigger}")

    # Every event so far was entered by hand, so what it says stays. An estimate that
    # nobody entered is left to the source.
    for column in ("report_at_follows_source", "eps_estimate_follows_source"):
        op.add_column(
            "earnings_events",
            sa.Column(column, sa.Boolean, server_default=sa.false(), nullable=False),
        )
    # Only raw SQL could have stored NaN, and no result can be recorded for it.
    op.execute("UPDATE earnings_events SET eps_estimate = NULL WHERE eps_estimate = 'NaN'")
    op.execute(
        "UPDATE earnings_events SET eps_estimate_follows_source = true WHERE eps_estimate IS NULL"
    )
    op.create_check_constraint("eps_estimate", "earnings_events", "eps_estimate <> 'NaN'")
