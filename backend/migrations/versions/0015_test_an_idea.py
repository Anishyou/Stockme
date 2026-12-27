"""Versions of a team with an instruction of the owner, and what became of testing them."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

FUNCTIONS = """
-- Whatever the code does: an instruction is only stored with a new version of a saved team, on top
-- of those that this team has, and with the idea that it was made from. It is an agent and a text,
-- and nothing else.
CREATE FUNCTION check_instructed_lineup() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    added jsonb := NEW.instructions -> -1;
BEGIN
    IF (
        added = jsonb_build_object('agent', added ->> 'agent', 'text', added ->> 'text')
        AND added ->> 'text' <> ''
        AND added ->> 'agent' IN (
            'filings', 'news', 'numbers', 'changes', 'bull', 'bear', 'judge', 'team'
        )
    ) IS NOT TRUE OR NOT EXISTS (
        SELECT FROM lineups WHERE id = NEW.based_on_id
        AND instructions = NEW.instructions - (-1)
    ) OR NOT EXISTS (
        SELECT FROM look_backs WHERE id = NEW.look_back_id AND idea_change IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'A new version adds one instruction to those of its team, from an idea'
            USING ERRCODE = 'SM261';
    END IF;
    -- Only what is answered after this moment counts for its test.
    NEW.created_at := clock_timestamp();
    RETURN NEW;
END $$;

CREATE FUNCTION date_version_decision() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM lineups WHERE id = NEW.lineup_id AND based_on_id IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'This team is no new version of another one, so there is no test to end'
            USING ERRCODE = 'SM262';
    END IF;
    NEW.decided_at := clock_timestamp();
    RETURN NEW;
END $$;

-- Teams are measured against the plain model. With an instruction, a single judge is a team.
CREATE FUNCTION check_one_model_alone() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF EXISTS (SELECT FROM lineups WHERE id = NEW.alone_id AND instructions <> '[]') THEN
        RAISE EXCEPTION 'One model alone has no instruction'
            USING ERRCODE = 'SM263';
    END IF;
    RETURN NEW;
END $$;
"""


def upgrade() -> None:
    # The trigger of 0002 that refuses any change of a lineup covers these as well.
    op.add_column("lineups", sa.Column("based_on_id", sa.Integer, sa.ForeignKey("lineups.id")))
    op.add_column(
        "lineups",
        sa.Column("instructions", JSONB, server_default=sa.text("'[]'"), nullable=False),
    )
    # No foreign key: check_instructed_lineup looks it up, and look backs can never be removed.
    op.add_column("lineups", sa.Column("look_back_id", sa.Integer))
    op.add_column("lineups", sa.Column("expected_effect", sa.Text))
    op.create_check_constraint(
        "instructions",
        "lineups",
        "jsonb_typeof(instructions) = 'array' AND "
        "num_nonnulls(based_on_id, look_back_id, expected_effect) = "
        "CASE instructions WHEN '[]' THEN 0 ELSE 3 END",
    )
    op.create_index("ix_lineups_based_on_id", "lineups", ["based_on_id"])

    op.create_table(
        "version_decisions",
        sa.Column("id", sa.Integer, sa.Identity(always=True), primary_key=True),
        sa.Column("lineup_id", sa.Integer, sa.ForeignKey("lineups.id"), nullable=False),
        sa.Column("decision", sa.String(10), nullable=False),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.CheckConstraint("decision IN ('keep', 'drop', 'open')", name="decision"),
    )
    op.create_index("ix_version_decisions_lineup_id", "version_decisions", ["lineup_id"])

    op.execute(FUNCTIONS)
    op.execute(
        "CREATE TRIGGER lineups_instructed BEFORE INSERT ON lineups FOR EACH ROW "
        "WHEN (NEW.instructions <> '[]') EXECUTE FUNCTION check_instructed_lineup()"
    )
    op.execute(
        "CREATE TRIGGER version_decisions_decided_at BEFORE INSERT ON version_decisions "
        "FOR EACH ROW EXECUTE FUNCTION date_version_decision()"
    )
    op.execute(
        "CREATE TRIGGER version_decisions_never_change "
        "BEFORE UPDATE OR DELETE OR TRUNCATE ON version_decisions "
        "FOR EACH STATEMENT EXECUTE FUNCTION refuse_change()"
    )
    op.execute(
        "CREATE TRIGGER forecast_switches_one_model BEFORE INSERT ON forecast_switches "
        "FOR EACH ROW EXECUTE FUNCTION check_one_model_alone()"
    )
    # ALWAYS: also in replica mode, as in 0002.
    for table, name in (
        ("lineups", "instructed"),
        ("version_decisions", "decided_at"),
        ("version_decisions", "never_change"),
        ("forecast_switches", "one_model"),
    ):
        op.execute(f"ALTER TABLE {table} ENABLE ALWAYS TRIGGER {table}_{name}")
