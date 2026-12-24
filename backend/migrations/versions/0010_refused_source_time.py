"""What the owner decided when the calendar source named another report time, and when."""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("refused_source_time", "time_decided_at"):
        op.add_column("earnings_events", sa.Column(name, sa.DateTime(timezone=True)))
