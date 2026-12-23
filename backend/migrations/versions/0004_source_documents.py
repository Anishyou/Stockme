"""Documents from data sources, and the days on which they were collected."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0002"
branch_labels = None
depends_on = None

# Runs before the CHECK constraints, so edit_date refuses a later version that
# names any other date than the one set here.
FUNCTION = """
CREATE FUNCTION date_source_document() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    newest integer;
BEGIN
    NEW.fetched_at := clock_timestamp();
    IF NEW.version > 1 THEN
        NEW.published_at := coalesce(NEW.published_at, NEW.fetched_at);
    END IF;
    SELECT max(version) INTO newest FROM source_documents
    WHERE (company_id, source, source_id) = (NEW.company_id, NEW.source, NEW.source_id);
    -- A version that exists already is left to the unique constraint, so that
    -- ON CONFLICT DO NOTHING works when two collections meet.
    IF NEW.version > coalesce(newest, 0) + 1 THEN
        RAISE EXCEPTION 'The versions of a document follow each other without a gap'
            USING ERRCODE = 'SM003';
    END IF;
    RETURN NEW;
END $$;
"""

# Name, moment, level, function. refuse_change() is from migration 0002.
TRIGGERS = [
    ("date", "BEFORE INSERT", "ROW", "date_source_document"),
    ("never_change", "BEFORE UPDATE OR DELETE OR TRUNCATE", "STATEMENT", "refuse_change"),
]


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

    op.execute(FUNCTION)
    for name, when, level, function in TRIGGERS:
        trigger = f"source_documents_{name}"
        op.execute(
            f"CREATE TRIGGER {trigger} {when} ON source_documents "
            f"FOR EACH {level} EXECUTE FUNCTION {function}()"
        )
        # ALWAYS: also when a session sets session_replication_role to "replica",
        # which switches ordinary triggers off.
        op.execute(f"ALTER TABLE source_documents ENABLE ALWAYS TRIGGER {trigger}")
