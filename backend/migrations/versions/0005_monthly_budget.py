"""The monthly budget: every limit that was ever set."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "budget_limits",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("limit_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column(
            "set_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.CheckConstraint("limit_usd >= 0", name="limit_usd"),
    )
    # The function is from 0002. ALWAYS: also in replica mode, as there.
    op.execute(
        "CREATE TRIGGER budget_limits_never_change "
        "BEFORE UPDATE OR DELETE OR TRUNCATE ON budget_limits "
        "FOR EACH STATEMENT EXECUTE FUNCTION refuse_change()"
    )
    op.execute("ALTER TABLE budget_limits ENABLE ALWAYS TRIGGER budget_limits_never_change")
