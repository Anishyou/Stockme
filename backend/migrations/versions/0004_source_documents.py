"""Documents from data sources, and the days on which they were collected."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_documents",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("source_id", sa.String(200), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "company_id", "source", "source_id", "version", name="uq_source_documents_version"
        ),
        sa.CheckConstraint("kind IN ('filing', 'news')", name="kind"),
        sa.CheckConstraint(
            "version = 1 OR (version > 1 AND published_at = fetched_at)", name="edit_date"
        ),
    )
    op.create_table(
        "collected_days",
        sa.Column("source", sa.String(40), primary_key=True),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id"), primary_key=True),
        sa.Column("day", sa.Date, primary_key=True),
    )

    # The function is from migration 0002. ALWAYS: also when a session sets
    # session_replication_role to "replica", which switches ordinary triggers off.
    op.execute(
        "CREATE TRIGGER source_documents_never_change "
        "BEFORE UPDATE OR DELETE OR TRUNCATE ON source_documents "
        "FOR EACH STATEMENT EXECUTE FUNCTION refuse_change()"
    )
    op.execute("ALTER TABLE source_documents ENABLE ALWAYS TRIGGER source_documents_never_change")
