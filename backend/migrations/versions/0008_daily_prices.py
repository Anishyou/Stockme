"""Daily closing prices, and the requests to sources that only allow so many a day."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

FUNCTION = """
CREATE FUNCTION date_daily_price() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    NEW.fetched_at := clock_timestamp();
    SELECT coalesce(max(number), 0) + 1 INTO NEW.number FROM daily_prices
    WHERE source = NEW.source AND trading_day = NEW.trading_day
        AND company_id IS NOT DISTINCT FROM NEW.company_id
        AND index_name IS NOT DISTINCT FROM NEW.index_name;
    RETURN NEW;
END $$;
"""

# Name, moment, level, function. refuse_change() is from migration 0002.
TRIGGERS = [
    ("date", "BEFORE INSERT", "ROW", "date_daily_price"),
    ("never_change", "BEFORE UPDATE OR DELETE OR TRUNCATE", "STATEMENT", "refuse_change"),
]


def upgrade() -> None:
    op.create_table(
        "daily_prices",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id")),
        sa.Column("index_name", sa.String(20)),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("trading_day", sa.Date, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        # Without a fixed number of places, so that nothing is rounded.
        sa.Column("close", sa.Numeric, nullable=False),
        sa.Column("adjusted_close", sa.Numeric, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            *("company_id", "index_name", "source", "trading_day", "number"),
            name="uq_daily_prices_number",
            postgresql_nulls_not_distinct=True,
        ),
        sa.CheckConstraint("num_nonnulls(company_id, index_name) = 1", name="owner"),
        # For Postgres, NaN and Infinity are larger than any number.
        sa.CheckConstraint(
            "close > 0 AND close < 'Infinity' "
            "AND adjusted_close > 0 AND adjusted_close < 'Infinity'",
            name="numbers",
        ),
    )
    op.execute(FUNCTION)
    for name, when, level, function in TRIGGERS:
        trigger = f"daily_prices_{name}"
        op.execute(
            f"CREATE TRIGGER {trigger} {when} ON daily_prices "
            f"FOR EACH {level} EXECUTE FUNCTION {function}()"
        )
        # ALWAYS: see migration 0002.
        op.execute(f"ALTER TABLE daily_prices ENABLE ALWAYS TRIGGER {trigger}")

    # Bookkeeping, not evidence: what came of a request is entered when it is over.
    op.create_table(
        "counted_requests",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("symbol", sa.String(30), nullable=False),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id")),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("calls", sa.Integer, nullable=False),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column(
            "asked_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "state IN ('open', 'answered', 'refused', 'failed', 'used_up')", name="state"
        ),
        sa.CheckConstraint("calls >= 0", name="calls"),
    )
    op.create_index("ix_counted_requests_provider_day", "counted_requests", ["provider", "day"])
    op.create_index("ix_counted_requests_company_id", "counted_requests", ["company_id", "purpose"])
