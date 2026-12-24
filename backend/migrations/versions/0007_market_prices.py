"""What an outside market thought of the same question when a forecast was locked."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0005"
branch_labels = None
depends_on = None

# The forecast is looked up here because foreign keys do not hold in replica mode.
FUNCTION = """
CREATE FUNCTION date_market_price() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    forecast forecasts%ROWTYPE;
BEGIN
    SELECT * INTO forecast FROM forecasts
    WHERE id = NEW.forecast_id AND question = 'eps_beat';
    IF forecast.id IS NULL THEN
        RAISE EXCEPTION 'A market price belongs to a locked forecast of eps_beat'
            USING ERRCODE = 'SM141';
    END IF;
    NEW.fetched_at := clock_timestamp();
    -- Later, the market knows more than the forecast did, and after the report it
    -- knows the result. Such a price must not pass for the one at the lock.
    IF NEW.fetched_at > forecast.locked_at + interval '5 minutes'
        OR NEW.fetched_at >= forecast.report_at
    THEN
        RAISE EXCEPTION 'The lock is too long ago for a market price'
            USING ERRCODE = 'SM142';
    END IF;
    RETURN NEW;
END $$;
"""

# Name, moment, level, function. refuse_change() is from migration 0002.
TRIGGERS = [
    ("date", "BEFORE INSERT", "ROW", "date_market_price"),
    ("never_change", "BEFORE UPDATE OR DELETE OR TRUNCATE", "STATEMENT", "refuse_change"),
]


def upgrade() -> None:
    op.create_table(
        "market_prices",
        sa.Column("forecast_id", sa.Integer, sa.ForeignKey("forecasts.id"), primary_key=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("price", sa.Numeric(7, 6)),
        sa.Column("bid", sa.Numeric(7, 6)),
        sa.Column("ask", sa.Numeric(7, 6)),
        sa.Column("volume", sa.Numeric(20, 6)),
        sa.Column("liquidity", sa.Numeric(20, 6)),
        sa.Column("url", sa.Text),
        sa.Column("question", sa.Text),
        sa.Column("eps", sa.Numeric(14, 4)),
        sa.Column("eps_basis", sa.String(10)),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('saved', 'not_covered', 'no_market', 'other_question', 'closed', "
            "'no_trades', 'failed')",
            name="status",
        ),
        sa.CheckConstraint("eps_basis IN ('gaap', 'ifrs', 'adjusted')", name="eps_basis"),
        sa.CheckConstraint(
            "CASE status WHEN 'saved' "
            "THEN num_nulls(price, volume, url, question, eps, eps_basis) = 0 "
            "ELSE num_nonnulls(price, bid, ask, volume, liquidity) = 0 END",
            name="complete",
        ),
        # BETWEEN refuses NaN as well, which Postgres sorts above every number.
        sa.CheckConstraint(
            "price BETWEEN 0 AND 1 AND bid BETWEEN 0 AND 1 AND ask BETWEEN 0 AND 1 "
            "AND volume >= 0 AND liquidity >= 0 AND 'NaN' NOT IN (volume, liquidity, eps)",
            name="numbers",
        ),
    )

    op.execute(FUNCTION)
    for name, when, level, function in TRIGGERS:
        trigger = f"market_prices_{name}"
        op.execute(
            f"CREATE TRIGGER {trigger} {when} ON market_prices "
            f"FOR EACH {level} EXECUTE FUNCTION {function}()"
        )
        # ALWAYS: also when a session sets session_replication_role to "replica",
        # which switches ordinary triggers off.
        op.execute(f"ALTER TABLE market_prices ENABLE ALWAYS TRIGGER {trigger}")
