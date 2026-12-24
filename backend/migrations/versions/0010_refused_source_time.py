"""The report time of the calendar source that the owner has looked at and refused."""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("earnings_events", sa.Column("refused_source_time", sa.DateTime(timezone=True)))
