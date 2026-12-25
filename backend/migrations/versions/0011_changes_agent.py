"""An agent that compares two reports, and which documents of a run those are."""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_lineup_agents_role"), "lineup_agents")
    op.create_check_constraint(
        "role",
        "lineup_agents",
        "role IN ('filings', 'news', 'numbers', 'changes', 'bull', 'bear', 'judge')",
    )
    op.add_column("run_documents", sa.Column("report", sa.String(10)))
    op.create_check_constraint("report", "run_documents", "report IN ('newest', 'earlier')")
