"""Questions about the share price, beside those about earnings reports."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
# 0008 (daily prices) comes from another branch. Once both are on main, this names it.
down_revision = "0007"
branch_labels = None
depends_on = None

FUNCTIONS = """
-- After the row and not before it: an insert that ends in ON CONFLICT DO NOTHING
-- would otherwise leave a subject behind that belongs to nothing.
CREATE FUNCTION add_subject() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    INSERT INTO subjects (id, kind) VALUES (NEW.id, TG_ARGV[0]);
    RETURN NULL;
END $$;

CREATE FUNCTION remove_subject() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    DELETE FROM subjects WHERE id = OLD.id;
    RETURN NULL;
END $$;

-- Looked up here because foreign keys do not hold in replica mode.
CREATE FUNCTION protect_subject() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF EXISTS (SELECT FROM earnings_events WHERE id = OLD.id)
        OR EXISTS (SELECT FROM price_questions WHERE id = OLD.id)
        OR EXISTS (SELECT FROM runs WHERE event_id = OLD.id)
    THEN
        RAISE EXCEPTION 'This subject belongs to a report, a price question or a run'
            USING ERRCODE = 'SM003';
    END IF;
    RETURN OLD;
END $$;

-- A subject and what belongs to it share their number, and runs only know that number.
CREATE FUNCTION keep_number() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    RAISE EXCEPTION 'A report keeps its number' USING ERRCODE = 'SM003';
END $$;

CREATE FUNCTION open_price_question() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    NEW.created_at := clock_timestamp();
    IF NEW.created_at >= NEW.lock_before THEN
        RAISE EXCEPTION 'The time to lock a forecast of this has passed' USING ERRCODE = 'SM221';
    END IF;
    RETURN NEW;
END $$;

-- Until now, the foreign key of a run held its report, so that nobody who was just
-- changing it (FOR UPDATE) could miss the run. The key points at the subject now.
CREATE FUNCTION hold_report() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    PERFORM FROM earnings_events WHERE id = NEW.event_id FOR KEY SHARE;
    IF FOUND <> (NEW.eps_basis IS NOT NULL) THEN
        RAISE EXCEPTION 'A run has an EPS basis if it is about a report, and only then'
            USING ERRCODE = 'SM004';
    END IF;
    RETURN NEW;
END $$;

-- As in 0002, but the deadline depends on what the run is about. A further kind of
-- question needs one more branch here.
CREATE OR REPLACE FUNCTION lock_forecast() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    subject subjects%ROWTYPE;
    due timestamptz;
BEGIN
    SELECT s.* INTO subject
    FROM runs r JOIN subjects s ON s.id = r.event_id
    WHERE r.id = NEW.run_id AND s.id = NEW.event_id;
    IF subject.kind = 'earnings' AND NEW.question IN ('eps_beat', 'beats_index') THEN
        -- The share lock makes a change of the report time wait until this commits.
        SELECT report_at INTO due FROM earnings_events WHERE id = subject.id FOR SHARE;
    ELSIF subject.kind = 'price' AND NEW.question = 'closes_above' THEN
        SELECT lock_before INTO due FROM price_questions WHERE id = subject.id;
    END IF;
    IF due IS NULL OR NEW.report_at IS DISTINCT FROM due THEN
        RAISE EXCEPTION 'A forecast must carry the event, question and report time of its run'
            USING ERRCODE = 'SM004';
    END IF;
    NEW.locked_at := clock_timestamp();
    IF NEW.locked_at >= due THEN
        RAISE EXCEPTION 'The report time has passed' USING ERRCODE = 'SM001';
    END IF;
    RETURN NEW;
END $$;

-- As in 0003, but a price question protects its company as well.
CREATE OR REPLACE FUNCTION protect_company() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF (TG_OP = 'DELETE' OR NEW.id <> OLD.id) AND (
        EXISTS (SELECT FROM price_questions WHERE company_id = OLD.id)
        OR EXISTS (
            SELECT FROM earnings_events e
            WHERE e.company_id = OLD.id AND (
                EXISTS (SELECT FROM runs WHERE event_id = e.id)
                OR EXISTS (SELECT FROM results WHERE event_id = e.id)
            )
        )
    ) THEN
        RAISE EXCEPTION 'This company has price questions, runs or results, so it stays'
            USING ERRCODE = 'SM003';
    END IF;
    RETURN coalesce(NEW, OLD);
END $$;

CREATE FUNCTION record_price_result() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    due timestamptz;
    latest integer;
BEGIN
    -- Makes a second result for the same question wait. If that one still looks at an
    -- older state, it gets a number that is taken, and the unique constraint refuses it.
    SELECT closes_at INTO due FROM price_questions WHERE id = NEW.question_id FOR UPDATE;
    IF due IS NULL THEN
        RAISE EXCEPTION 'There is no price question %', NEW.question_id USING ERRCODE = '23503';
    END IF;
    NEW.recorded_at := clock_timestamp();
    IF NEW.recorded_at < due THEN
        RAISE EXCEPTION 'The day asked about has not ended yet' USING ERRCODE = 'SM051';
    END IF;
    SELECT max(number) INTO latest FROM price_results WHERE question_id = NEW.question_id;
    IF latest IS NOT NULL AND NEW.reason IS NULL THEN
        RAISE EXCEPTION 'There is a result already. A correction needs a reason'
            USING ERRCODE = 'SM052';
    ELSIF latest IS NULL AND NEW.reason IS NOT NULL THEN
        RAISE EXCEPTION 'There is no result to correct yet' USING ERRCODE = 'SM053';
    END IF;
    NEW.number := coalesce(latest, 0) + 1;
    RETURN NEW;
END $$;

-- As in 0006, and also for questions about the share price. Those lock days before the
-- answer is known, so only the five minutes count.
CREATE OR REPLACE FUNCTION date_market_price() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    forecast forecasts%ROWTYPE;
BEGIN
    SELECT * INTO forecast FROM forecasts
    WHERE id = NEW.forecast_id AND question IN ('eps_beat', 'closes_above');
    IF forecast.id IS NULL THEN
        RAISE EXCEPTION 'A market price belongs to a locked forecast of eps_beat or closes_above'
            USING ERRCODE = 'SM141';
    END IF;
    NEW.fetched_at := clock_timestamp();
    -- Later, the market knows more than the forecast did, and after the report it
    -- knows the result. Such a price must not pass for the one at the lock.
    IF NEW.fetched_at > forecast.locked_at + interval '5 minutes'
        OR (forecast.question = 'eps_beat' AND NEW.fetched_at >= forecast.report_at)
    THEN
        RAISE EXCEPTION 'The lock is too long ago for a market price'
            USING ERRCODE = 'SM142';
    END IF;
    RETURN NEW;
END $$;
"""

# Table, name, moment, level, function. refuse_change() is from migration 0002.
TRIGGERS = [
    ("earnings_events", "add_subject", "AFTER INSERT", "ROW", "add_subject('earnings')"),
    ("earnings_events", "remove_subject", "AFTER DELETE", "ROW", "remove_subject()"),
    # Runs no longer refer to this table directly, so emptying it would not reach them.
    ("earnings_events", "never_empty", "BEFORE TRUNCATE", "STATEMENT", "refuse_change()"),
    # Price questions refuse every change, see below.
    (
        "earnings_events",
        "keep_number",
        "BEFORE UPDATE",
        "ROW WHEN (NEW.id <> OLD.id)",
        "keep_number()",
    ),
    ("runs", "hold_report", "BEFORE INSERT", "ROW", "hold_report()"),
    ("price_questions", "add_subject", "AFTER INSERT", "ROW", "add_subject('price')"),
    ("price_questions", "open", "BEFORE INSERT", "ROW", "open_price_question()"),
    ("price_results", "record", "BEFORE INSERT", "ROW", "record_price_result()"),
    ("subjects", "protect", "BEFORE DELETE", "ROW", "protect_subject()"),
    ("subjects", "never_change", "BEFORE UPDATE OR TRUNCATE", "STATEMENT", "refuse_change()"),
    *(
        (
            table,
            "never_change",
            "BEFORE UPDATE OR DELETE OR TRUNCATE",
            "STATEMENT",
            "refuse_change()",
        )
        for table in ("price_questions", "price_results")
    ),
]


def moment(name, **options):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, **options)


def number(name):
    return sa.Column(name, sa.Numeric(14, 4), nullable=False)


def subject_id():
    return sa.Column(
        "id",
        sa.Integer,
        sa.ForeignKey("subjects.id", deferrable=True, initially="DEFERRED"),
        server_default=sa.text("nextval('subject_ids')"),
        primary_key=True,
    )


def share_the_numbers() -> None:
    """Reports keep their numbers, and so does everything that refers to them."""
    op.execute("CREATE SEQUENCE subject_ids")
    op.create_table(
        "subjects",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.CheckConstraint("kind IN ('earnings', 'price')", name="kind"),
    )
    # New reports go on where the old sequence stopped, so that no number is used twice.
    op.execute(
        "SELECT setval('subject_ids', nextval(pg_get_serial_sequence('earnings_events', 'id')), "
        "false)"
    )
    op.execute("INSERT INTO subjects (id, kind) SELECT id, 'earnings' FROM earnings_events")
    op.execute("ALTER TABLE earnings_events ALTER COLUMN id DROP IDENTITY")
    op.execute("ALTER TABLE earnings_events ALTER COLUMN id SET DEFAULT nextval('subject_ids')")
    op.create_foreign_key(
        "fk_earnings_events_id_subjects",
        "earnings_events",
        "subjects",
        ["id"],
        ["id"],
        deferrable=True,
        initially="DEFERRED",
    )
    for table in ("runs", "forecasts"):
        op.drop_constraint(f"fk_{table}_event_id_earnings_events", table)
        op.create_foreign_key(
            f"fk_{table}_event_id_subjects", table, "subjects", ["event_id"], ["id"]
        )


def create_tables() -> None:
    op.create_table(
        "price_questions",
        subject_id(),
        sa.Column("company_id", sa.Integer, sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("day", sa.Date, nullable=False),
        number("level"),
        sa.Column("level_kind", sa.String(10), nullable=False),
        number("last_close"),
        sa.Column("last_close_day", sa.Date, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("horizon", sa.String(10), nullable=False),
        moment("lock_before"),
        moment("closes_at"),
        moment("created_at", server_default=sa.func.clock_timestamp()),
        sa.UniqueConstraint(
            "company_id", "day", "level", name="uq_price_questions_company_day_level"
        ),
        sa.CheckConstraint("horizon IN ('week', 'month', 'quarter')", name="horizon"),
        sa.CheckConstraint("level_kind IN ('last_close', 'chosen')", name="level_kind"),
        sa.CheckConstraint(
            "level > 0 AND last_close > 0 AND 'NaN' NOT IN (level, last_close)", name="numbers"
        ),
        sa.CheckConstraint("(level_kind = 'last_close') = (level = last_close)", name="last_close"),
        sa.CheckConstraint(
            "last_close_day < day AND lock_before < closes_at "
            "AND lock_before < (day::timestamp AT TIME ZONE 'UTC')",
            name="days",
        ),
        sa.CheckConstraint("closes_at >= (day::timestamp AT TIME ZONE 'UTC')", name="close"),
    )
    op.create_index("ix_price_questions_closes_at", "price_questions", ["closes_at"])
    op.create_table(
        "price_results",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("question_id", sa.Integer, sa.ForeignKey("price_questions.id"), nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        number("close"),
        sa.Column("shares", sa.Numeric(20, 10), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("reason", sa.Text),
        moment("recorded_at", server_default=sa.func.clock_timestamp()),
        sa.UniqueConstraint("question_id", "number", name="uq_price_results_question_number"),
        sa.CheckConstraint(
            "close > 0 AND shares > 0 AND 'NaN' NOT IN (close, shares)", name="numbers"
        ),
        sa.CheckConstraint("(number = 1) = (reason IS NULL)", name="reason"),
    )


def make_room_for_price_forecasts() -> None:
    """Every row that exists passes the new checks, because its basis was required before."""
    op.alter_column("runs", "eps_basis", nullable=True)
    op.create_check_constraint("eps_basis", "runs", "eps_estimate IS NULL OR eps_basis IS NOT NULL")
    op.alter_column("forecasts", "eps_basis", nullable=True)
    op.drop_constraint(op.f("ck_forecasts_question"), "forecasts")
    op.create_check_constraint(
        "question", "forecasts", "question IN ('eps_beat', 'beats_index', 'closes_above')"
    )
    op.create_check_constraint(
        "eps_basis",
        "forecasts",
        "CASE question WHEN 'closes_above' THEN num_nonnulls(eps_estimate, eps_basis) = 0 "
        "ELSE eps_basis IS NOT NULL END",
    )

    op.add_column("market_prices", sa.Column("day", sa.Date))
    op.add_column("market_prices", sa.Column("level", sa.Numeric(14, 4)))
    op.drop_constraint(op.f("ck_market_prices_complete"), "market_prices")
    op.drop_constraint(op.f("ck_market_prices_numbers"), "market_prices")
    op.create_check_constraint(
        "complete",
        "market_prices",
        "CASE status WHEN 'saved' "
        "THEN num_nulls(price, volume, url, question) = 0 "
        "AND (num_nonnulls(eps, eps_basis), num_nonnulls(day, level)) IN ((2, 0), (0, 2)) "
        "ELSE num_nonnulls(price, bid, ask, volume, liquidity) = 0 END",
    )
    op.create_check_constraint(
        "numbers",
        "market_prices",
        "price BETWEEN 0 AND 1 AND bid BETWEEN 0 AND 1 AND ask BETWEEN 0 AND 1 "
        "AND volume >= 0 AND liquidity >= 0 AND 'NaN' NOT IN (volume, liquidity, eps, level)",
    )


def upgrade() -> None:
    share_the_numbers()
    create_tables()
    make_room_for_price_forecasts()
    op.execute(FUNCTIONS)
    for table, name, when, level, function in TRIGGERS:
        op.execute(
            f"CREATE TRIGGER {table}_{name} {when} ON {table} "
            f"FOR EACH {level} EXECUTE FUNCTION {function}"
        )
        # ALWAYS: see migration 0002.
        op.execute(f"ALTER TABLE {table} ENABLE ALWAYS TRIGGER {table}_{name}")
