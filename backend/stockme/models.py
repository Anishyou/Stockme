import json
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Numeric,
    Sequence,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, foreign, mapped_column, relationship

from stockme.db import Base


class Country(StrEnum):
    US = "US"
    DE = "DE"


class EpsBasis(StrEnum):
    """Which earnings-per-share figure an estimate and its result refer to."""

    GAAP = "gaap"
    IFRS = "ifrs"
    ADJUSTED = "adjusted"


class Role(StrEnum):
    FILINGS = "filings"
    NEWS = "news"
    NUMBERS = "numbers"
    CHANGES = "changes"  # Compares the newest report with the one before it.
    BULL = "bull"
    BEAR = "bear"
    JUDGE = "judge"


class ReportMark(StrEnum):
    """Which of two reports that are compared a document of a run belongs to."""

    NEWEST = "newest"
    EARLIER = "earlier"


class ChangeKind(StrEnum):
    """What a change between two reports is about."""

    OUTLOOK = "outlook"
    PROMISE = "promise"
    RISK = "risk"
    OTHER = "other"


class Direction(StrEnum):
    """What a change means for the company."""

    BETTER = "better"
    WORSE = "worse"
    UNCLEAR = "unclear"


class RunStatus(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentState(StrEnum):
    WAITING = "waiting"
    WORKING = "working"
    DONE = "done"
    FAILED = "failed"
    STOPPED = "stopped"  # The run ended before this agent did.


class Question(StrEnum):
    EPS_BEAT = "eps_beat"
    BEATS_INDEX = "beats_index"
    CLOSES_ABOVE = "closes_above"


# What is asked about an earnings report. The other one is asked about a day.
REPORT_QUESTIONS = (Question.EPS_BEAT, Question.BEATS_INDEX)


class SubjectKind(StrEnum):
    """What a run and its forecasts can be about."""

    EARNINGS = "earnings"
    PRICE = "price"


class Horizon(StrEnum):
    """How far ahead a price question looks. The limits are in questions/terms.py."""

    WEEK = "week"
    MONTH = "month"
    QUARTER = "quarter"


class LevelKind(StrEnum):
    LAST_CLOSE = "last_close"  # So "above" means that the share goes up.
    CHOSEN = "chosen"


class NotStarted(StrEnum):
    """Why nothing has started by itself."""

    NO_ESTIMATE = "no_estimate"
    NOTHING_TO_READ = "nothing_to_read"
    NO_CLOSE = "no_close"
    NO_KEY = "no_key"
    NO_BUDGET = "no_budget"
    BUDGET_TOO_LOW = "budget_too_low"
    DEARER = "dearer"  # Than the owner agreed to.
    NO_PRICE = "no_price"
    REPORTED = "reported"
    MOVED = "moved"
    OTHER = "other"


class LookBackStatus(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class Cause(StrEnum):
    """Why a forecast turned out as it did. What each one means is in looking_back/causes.py."""

    NOT_KNOWABLE = "not_knowable"
    NOTHING_MISSED = "nothing_missed"
    OVERLOOKED = "overlooked"
    WEIGHED_WRONGLY = "weighed_wrongly"
    WRONG_FACTS = "wrong_facts"
    NOT_AMONG_DOCUMENTS = "not_among_documents"
    TOO_SURE = "too_sure"
    ARGUMENTS_HELD = "arguments_held"
    RIGHT_BY_LUCK = "right_by_luck"
    SOMETHING_ELSE = "something_else"


class IdeaDecision(StrEnum):
    WORTH_TESTING = "worth_testing"
    DROPPED = "dropped"
    UNDECIDED = "undecided"  # After an undo.


class VersionDecision(StrEnum):
    """What became of testing a new version of a team."""

    KEEP = "keep"
    DROP = "drop"
    OPEN = "open"  # Also after an undo.


def one_of(column: str, values: Iterable[StrEnum]) -> CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=column)


HOME_INDEX = {Country.US: "S&P 500", Country.DE: "DAX"}


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (
        UniqueConstraint("country", "ticker", name="uq_companies_country_ticker"),
        CheckConstraint("country IN ('US', 'DE')", name="country"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    ticker: Mapped[str] = mapped_column(String(12))
    country: Mapped[str] = mapped_column(String(2))
    isin: Mapped[str | None] = mapped_column(String(12), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    events: Mapped[list["EarningsEvent"]] = relationship(back_populates="company")

    @property
    def home_index(self) -> str:
        return HOME_INDEX[Country(self.country)]


# Shared by all kinds, so that a number means one report or one price question, never both.
SUBJECT_IDS = Sequence("subject_ids", metadata=Base.metadata)


class Subject(Base):
    """Whatever can be forecast: only its number and which table has the rest.

    Triggers add and remove these rows together with the report or question. Runs and
    forecasts point here, so everything that counts per subject works for each kind.
    """

    __tablename__ = "subjects"
    __table_args__ = (one_of("kind", SubjectKind),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    kind: Mapped[str] = mapped_column(String(10))


def subject_id() -> Mapped[int]:
    """Deferred, because the trigger adds the subject after the row itself. Before it, an
    insert that does nothing (ON CONFLICT) would leave a subject behind."""
    return mapped_column(
        ForeignKey("subjects.id", deferrable=True, initially="DEFERRED"),
        SUBJECT_IDS,
        server_default=SUBJECT_IDS.next_value(),
        primary_key=True,
    )


class EarningsEvent(Base):
    __tablename__ = "earnings_events"
    __table_args__ = (
        UniqueConstraint("company_id", "period", name="uq_earnings_events_company_period"),
        CheckConstraint("eps_basis IN ('gaap', 'ifrs', 'adjusted')", name="eps_basis"),
        # Postgres stores NaN in any numeric column, but nothing can be compared with it.
        CheckConstraint("eps_estimate <> 'NaN'", name="eps_estimate"),
        Index("ix_earnings_events_report_at", "report_at"),
    )

    id: Mapped[int] = subject_id()
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    period: Mapped[str] = mapped_column(String(7))
    report_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    eps_estimate: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    eps_basis: Mapped[str] = mapped_column(String(10))
    currency: Mapped[str] = mapped_column(String(3))
    # Whether a data source may change the value. False as soon as the owner sets it.
    report_at_follows_source: Mapped[bool] = mapped_column(server_default=false())
    eps_estimate_follows_source: Mapped[bool] = mapped_column(server_default=false())
    # The source named an earlier time. Either the owner has refused it, which is here, or has
    # changed ours. The second is when that was, or when the owner took it back.
    refused_source_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    time_decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    company: Mapped[Company] = relationship(back_populates="events")


class PriceQuestion(Base):
    """Will the share close above the level on that day? Triggers refuse any change."""

    __tablename__ = "price_questions"
    __table_args__ = (
        UniqueConstraint("company_id", "day", "level", name="uq_price_questions_company_day_level"),
        one_of("horizon", Horizon),
        one_of("level_kind", LevelKind),
        CheckConstraint(
            "level > 0 AND last_close > 0 AND 'NaN' NOT IN (level, last_close)", name="numbers"
        ),
        CheckConstraint("(level_kind = 'last_close') = (level = last_close)", name="last_close"),
        # Whatever the calendar in the code says: never on the day itself.
        CheckConstraint(
            "last_close_day < day AND lock_before < closes_at "
            "AND lock_before < (day::timestamp AT TIME ZONE 'UTC')",
            name="days",
        ),
        CheckConstraint("closes_at >= (day::timestamp AT TIME ZONE 'UTC')", name="close"),
        Index("ix_price_questions_closes_at", "closes_at"),
    )

    id: Mapped[int] = subject_id()
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    day: Mapped[date]
    level: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    level_kind: Mapped[str] = mapped_column(String(10))
    # The newest one when the question was asked. The level counts in the shares of its day.
    last_close: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    last_close_day: Mapped[date]
    currency: Mapped[str] = mapped_column(String(3))
    horizon: Mapped[str] = mapped_column(String(10))
    lock_before: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set by a trigger from the database's clock, whatever the insert says.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )

    company: Mapped[Company] = relationship()


# Until when a forecast can be locked, whatever it is about. For queries that join both
# tables from the outside. The trigger `lock_forecast` has the last word.
DEADLINE = func.coalesce(EarningsEvent.report_at, PriceQuestion.lock_before)


class PriceResult(Base):
    """How the share closed on the day of a question. Facts, never a yes or no.

    Rows never change. As in `Result`, a correction is another row, and the highest number counts.
    """

    __tablename__ = "price_results"
    __table_args__ = (
        UniqueConstraint("question_id", "number", name="uq_price_results_question_number"),
        CheckConstraint(
            "close > 0 AND shares > 0 AND 'NaN' NOT IN (close, shares)", name="numbers"
        ),
        CheckConstraint("(number = 1) = (reason IS NULL)", name="reason"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("price_questions.id"))
    # Set by a trigger, like the time below.
    number: Mapped[int] = mapped_column(server_default=FetchedValue())
    close: Mapped[Decimal] = mapped_column(Numeric(14, 4))  # As published on that day.
    # What one share of the day of the last close has become: 2 after a split of two for one.
    shares: Mapped[Decimal] = mapped_column(Numeric(20, 10))
    currency: Mapped[str] = mapped_column(String(3))
    source: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str | None] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class Result(Base):
    """What happened after a report: facts, never a yes or no.

    Rows never change. A correction is another row with the next number and a reason,
    and the highest number counts.
    """

    __tablename__ = "results"
    __table_args__ = (
        UniqueConstraint("event_id", "question", "number", name="uq_results_event_question_number"),
        one_of("question", REPORT_QUESTIONS),
        one_of("eps_basis", EpsBasis),
        CheckConstraint(
            "CASE question WHEN 'eps_beat' "
            "THEN num_nulls(reported_eps, eps_basis, currency) = 0 "
            "AND num_nonnulls(share_change_pct, index_change_pct, index_name) = 0 "
            "ELSE num_nulls(share_change_pct, index_change_pct, index_name) = 0 "
            "AND num_nonnulls(reported_eps, eps_basis, currency) = 0 END",
            name="facts",
        ),
        CheckConstraint(
            "'NaN' NOT IN (reported_eps, share_change_pct, index_change_pct, event_eps_estimate)",
            name="numbers",
        ),
        CheckConstraint("(number = 1) = (reason IS NULL)", name="reason"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("earnings_events.id"))
    question: Mapped[str] = mapped_column(String(20))
    # Set by a trigger, like the time and the estimate of the event below.
    number: Mapped[int] = mapped_column(server_default=FetchedValue())
    # For eps_beat.
    reported_eps: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    eps_basis: Mapped[str | None] = mapped_column(String(10))
    currency: Mapped[str | None] = mapped_column(String(3))
    # For beats_index.
    share_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    index_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    index_name: Mapped[str | None] = mapped_column(String(20))
    # What the event said when its first result was recorded. Only the base rate uses it.
    event_eps_estimate: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 4), server_default=FetchedValue()
    )
    event_eps_basis: Mapped[str | None] = mapped_column(String(10), server_default=FetchedValue())
    event_currency: Mapped[str | None] = mapped_column(String(3), server_default=FetchedValue())
    source_url: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class Lineup(Base):
    """A saved set of agents. Triggers refuse any change, because votes refer to it.

    Most have no `instructions`. A new version of a saved team has the same agents and, as one
    `{"agent": ..., "text": ...}` each, the instructions of that team and one more from the owner.
    So whoever looks for a lineup by its agents has to ask for its instructions as well.
    """

    __tablename__ = "lineups"
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(instructions) = 'array' AND "
            "num_nonnulls(based_on_id, look_back_id, expected_effect) = "
            "CASE instructions WHEN '[]' THEN 0 ELSE 3 END",
            name="instructions",
        ),
        Index("ix_lineups_based_on_id", "based_on_id"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    based_on_id: Mapped[int | None] = mapped_column(ForeignKey("lineups.id"))
    instructions: Mapped[list[dict[str, str]]] = mapped_column(JSONB, server_default=text("'[]'"))
    # Whose idea the last instruction was made from. A trigger makes sure that it is there.
    look_back_id: Mapped[int | None]
    expected_effect: Mapped[str | None] = mapped_column(Text)  # Written down before the test.

    agents: Mapped[list["LineupAgent"]] = relationship(order_by="LineupAgent.position")
    based_on: Mapped["Lineup | None"] = relationship(remote_side="Lineup.id")


class DecidedVersion(Base):
    """What the owner thinks of a new version after its test. The latest row counts."""

    __tablename__ = "version_decisions"
    __table_args__ = (
        one_of("decision", VersionDecision),
        Index("ix_version_decisions_lineup_id", "lineup_id"),
    )

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    lineup_id: Mapped[int] = mapped_column(ForeignKey("lineups.id"))
    decision: Mapped[str] = mapped_column(String(10))
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class LineupAgent(Base):
    __tablename__ = "lineup_agents"
    __table_args__ = (
        UniqueConstraint("lineup_id", "position", name="uq_lineup_agents_lineup_position"),
        one_of("role", Role),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    lineup_id: Mapped[int] = mapped_column(ForeignKey("lineups.id"))
    position: Mapped[int]
    role: Mapped[str] = mapped_column(String(10))
    model: Mapped[str] = mapped_column(String(200))


class Run(Base):
    """One lineup working on one report or price question. The estimate is the one its agents
    are shown. A price question has none, and no basis either."""

    __tablename__ = "runs"
    __table_args__ = (
        one_of("status", RunStatus),
        CheckConstraint("eps_estimate IS NULL OR eps_basis IS NOT NULL", name="eps_basis"),
        Index("ix_runs_event_id", "event_id"),
        # Two loops at once, a restart or a failure cannot start the same twice.
        Index(
            "uq_runs_by_itself",
            "event_id",
            "lineup_id",
            unique=True,
            postgresql_where=text("by_itself"),
        ),
        # One at a time, so that a start by hand finds room.
        Index(
            "uq_runs_by_itself_running",
            "by_itself",
            unique=True,
            postgresql_where=text("by_itself AND status = 'running'"),
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    # The subject: a report or a price question.
    event_id: Mapped[int] = mapped_column(ForeignKey("subjects.id"))
    lineup_id: Mapped[int] = mapped_column(ForeignKey("lineups.id"))
    # Which prompts its agents are given. Empty for runs from before this was kept that
    # never called a model.
    prompt_version: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10))
    error: Mapped[str | None] = mapped_column(Text)
    budget_usd: Mapped[Decimal] = mapped_column(Numeric(14, 8))
    eps_estimate: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    eps_basis: Mapped[str | None] = mapped_column(String(10))
    currency: Mapped[str] = mapped_column(String(3))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Stored documents that it did not get, as the API shows them. Null for runs from before.
    left_out: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    # Nobody pressed start. A trigger only lets that happen as the switch says.
    by_itself: Mapped[bool] = mapped_column(server_default=false())

    # One of the two is there.
    event: Mapped[EarningsEvent | None] = relationship(
        primaryjoin=lambda: foreign(Run.event_id) == EarningsEvent.id, viewonly=True
    )
    price_question: Mapped[PriceQuestion | None] = relationship(
        primaryjoin=lambda: foreign(Run.event_id) == PriceQuestion.id, viewonly=True
    )
    documents: Mapped[list["RunDocument"]] = relationship(order_by="RunDocument.id")
    agents: Mapped[list["RunAgent"]] = relationship()


class RunDocument(Base):
    __tablename__ = "run_documents"
    __table_args__ = (
        UniqueConstraint("run_id", "name", name="uq_run_documents_run_name"),
        one_of("report", ReportMark),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    name: Mapped[str] = mapped_column(String(12))  # What claims call it, such as D1.
    title: Mapped[str] = mapped_column(String(300))
    url: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    text: Mapped[str] = mapped_column(Text)
    # Set if two reports are there to be compared. The earlier one is not for the other analysts.
    report: Mapped[str | None] = mapped_column(String(10))


class RunAgent(Base):
    """How far one agent is in one run, and what came of it."""

    __tablename__ = "run_agents"
    __table_args__ = (one_of("state", AgentState),)

    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), primary_key=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("lineup_agents.id"), primary_key=True)
    state: Mapped[str] = mapped_column(String(10))
    claims: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'"))
    claims_dropped: Mapped[int] = mapped_column(server_default=text("0"))
    # A judge's own explanation, or why there was nothing to compare.
    reason: Mapped[str | None] = mapped_column(Text)

    agent: Mapped[LineupAgent] = relationship()


class AgentCall(Base):
    """One request to a model, written before it is sent so that a crash cannot hide its cost.

    Role and model are read through the agent, which can never change.
    """

    __tablename__ = "agent_calls"
    __table_args__ = (
        ForeignKeyConstraint(
            ["run_id", "agent_id"],
            ["run_agents.run_id", "run_agents.agent_id"],
            name="fk_agent_calls_run_agent",
        ),
        Index("ix_agent_calls_run_agent", "run_id", "agent_id"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    run_id: Mapped[int]
    agent_id: Mapped[int]
    prompt_version: Mapped[str] = mapped_column(String(20))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    duration_ms: Mapped[int | None]
    output: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    reserved_usd: Mapped[Decimal] = mapped_column(Numeric(14, 8))
    # Empty while the call is open. Without a price from the provider it is the
    # full reservation, and cost_known is false.
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 8))
    cost_known: Mapped[bool | None]


class BudgetLimit(Base):
    """What models may cost in a month. The latest row counts; triggers keep the others."""

    __tablename__ = "budget_limits"
    __table_args__ = (CheckConstraint("limit_usd >= 0", name="limit_usd"),)

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    limit_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    # Set by a trigger from the database's clock, whatever the insert says.
    set_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class Forecast(Base):
    """A locked answer to one question. Triggers refuse late, changed and deleted rows."""

    __tablename__ = "forecasts"
    __table_args__ = (
        UniqueConstraint("run_id", "question", name="uq_forecasts_run_question"),
        one_of("question", Question),
        CheckConstraint("question <> 'eps_beat' OR eps_estimate IS NOT NULL", name="estimate"),
        CheckConstraint(
            "CASE question WHEN 'closes_above' THEN num_nonnulls(eps_estimate, eps_basis) = 0 "
            "ELSE eps_basis IS NOT NULL END",
            name="eps_basis",
        ),
        CheckConstraint(
            "digest = encode(sha256(convert_to(statement, 'UTF8')), 'hex')", name="digest"
        ),
        Index("ix_forecasts_event_id", "event_id"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    event_id: Mapped[int] = mapped_column(ForeignKey("subjects.id"))
    question: Mapped[str] = mapped_column(String(20))
    median: Mapped[Decimal] = mapped_column(Numeric(7, 6))  # The one that counts.
    geometric_mean: Mapped[Decimal] = mapped_column(Numeric(7, 6))
    mean: Mapped[Decimal] = mapped_column(Numeric(7, 6))
    # Score against these, never against the event, which can still be edited.
    eps_estimate: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    eps_basis: Mapped[str | None] = mapped_column(String(10))
    currency: Mapped[str] = mapped_column(String(3))
    # The deadline: the report time, or `lock_before` of a price question.
    report_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set by a trigger from the database's clock, whatever the insert says.
    locked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    statement: Mapped[str] = mapped_column(Text)
    digest: Mapped[str] = mapped_column(String(64))

    votes: Mapped[list["Vote"]] = relationship()

    @property
    def index_name(self) -> str | None:
        """Only the statement keeps it. The company may have another home by now."""
        name: str | None = json.loads(self.statement).get("index")
        return name


class Vote(Base):
    __tablename__ = "votes"

    forecast_id: Mapped[int] = mapped_column(ForeignKey("forecasts.id"), primary_key=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("lineup_agents.id"), primary_key=True)
    yes: Mapped[Decimal] = mapped_column(Numeric(7, 6))
    no: Mapped[Decimal] = mapped_column(Numeric(7, 6))
    probability: Mapped[Decimal] = mapped_column(Numeric(7, 6))

    agent: Mapped[LineupAgent] = relationship()


class LookBack(Base):
    """One agent's explanation of how one forecast turned out, about one result.

    Triggers refuse any change once it has ended. Nothing in here may reach an agent of a run by
    itself: it knows what happened. An idea can become an instruction, but only with the text that
    the owner has read and saved, see api/ideas.py.
    """

    __tablename__ = "look_backs"
    __table_args__ = (
        CheckConstraint("num_nonnulls(result_id, price_result_id) = 1", name="result"),
        CheckConstraint("call IN ('right', 'wrong', 'no_call')", name="call"),
        one_of("status", LookBackStatus),
        one_of("cause", Cause),
        CheckConstraint("limit_usd >= 0", name="limit_usd"),
        CheckConstraint("(status = 'running') = (finished_at IS NULL)", name="finished_at"),
        CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="error"),
        CheckConstraint(
            "num_nonnulls(explanation, cause) = CASE status WHEN 'done' THEN 2 ELSE 0 END",
            name="explanation",
        ),
        CheckConstraint(
            "num_nonnulls(idea_change, idea_agent, idea_effect) = 0 OR (call = 'wrong' "
            "AND status = 'done' AND num_nulls(idea_change, idea_agent, idea_effect) = 0)",
            name="idea",
        ),
        Index("ix_look_backs_forecast_id", "forecast_id"),
        Index(
            "uq_look_backs_running",
            "forecast_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
        Index(
            "uq_look_backs_by_itself_result_id",
            "result_id",
            unique=True,
            postgresql_where=text("by_itself"),
        ),
        Index(
            "uq_look_backs_by_itself_price_result_id",
            "price_result_id",
            unique=True,
            postgresql_where=text("by_itself"),
        ),
    )

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    forecast_id: Mapped[int] = mapped_column(ForeignKey("forecasts.id"))
    # One of the two. A corrected result is another row, so it gets a look back of its own.
    # A trigger makes sure that it is there and belongs to the forecast.
    result_id: Mapped[int | None]
    price_result_id: Mapped[int | None]
    by_itself: Mapped[bool]
    model: Mapped[str] = mapped_column(String(200))
    prompt_version: Mapped[str] = mapped_column(String(20))
    limit_usd: Mapped[Decimal] = mapped_column(Numeric(14, 8))
    call: Mapped[str] = mapped_column(String(10))  # Worked out by code, never by the model.
    later_documents: Mapped[int]  # How many from after the lock it was given.
    # Whether the day after the result had ended, so that nothing more could be published.
    day_was_over: Mapped[bool]
    status: Mapped[str] = mapped_column(String(10))
    error: Mapped[str | None] = mapped_column(Text)
    explanation: Mapped[str | None] = mapped_column(Text)
    cause: Mapped[str | None] = mapped_column(String(20))
    points: Mapped[list[dict[str, str | None]]] = mapped_column(JSONB, server_default=text("'[]'"))
    points_dropped: Mapped[int] = mapped_column(server_default=text("0"))
    idea_change: Mapped[str | None] = mapped_column(Text)
    # A role, or the whole team. Not checked here, so that a new role needs no change.
    idea_agent: Mapped[str | None] = mapped_column(String(20))
    idea_effect: Mapped[str | None] = mapped_column(Text)
    # Both set by a trigger.
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LookBackCall(Base):
    """One request to a model, as in `AgentCall`."""

    __tablename__ = "look_back_calls"
    __table_args__ = (Index("ix_look_back_calls_look_back_id", "look_back_id"),)

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    look_back_id: Mapped[int] = mapped_column(ForeignKey("look_backs.id"))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    duration_ms: Mapped[int | None]
    output: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    reserved_usd: Mapped[Decimal] = mapped_column(Numeric(14, 8))
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 8))
    cost_known: Mapped[bool | None]


class LookBackSwitch(Base):
    """Whether results are looked back on by themselves, and by which model. The latest row
    counts; triggers keep the others."""

    __tablename__ = "look_back_switches"
    __table_args__ = (
        CheckConstraint(
            "is_on = (at_most_usd IS NOT NULL) AND (at_most_usd IS NULL OR at_most_usd >= 0)",
            name="at_most_usd",
        ),
    )

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    is_on: Mapped[bool]
    model: Mapped[str] = mapped_column(String(200))
    # What the owner saw that one can cost at most, and agreed to. None costs more by itself.
    at_most_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    set_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class ForecastSwitch(Base):
    """Whether forecasts start by themselves, and with whom. The latest row of a kind counts;
    triggers keep the others, because they say what should have started when."""

    __tablename__ = "forecast_switches"
    __table_args__ = (
        one_of("kind", SubjectKind),
        CheckConstraint(
            "at_most_usd IS NULL OR (is_on AND at_most_usd >= 0)",
            name="at_most_usd",
        ),
    )

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))
    is_on: Mapped[bool]
    lineup_id: Mapped[int] = mapped_column(ForeignKey("lineups.id"))
    # One model alone, which is asked the same right after the team.
    alone_id: Mapped[int | None] = mapped_column(ForeignKey("lineups.id"))
    # What the owner agreed that one run may cost. Empty only if all models are fake.
    at_most_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    set_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class StartNote(Base):
    """What was in the way of a start by itself when it was tried, because nobody can tell later.
    One row for each reason in a row, not for each try. Triggers refuse any change."""

    __tablename__ = "start_notes"
    __table_args__ = (
        one_of("reason", NotStarted),
        CheckConstraint("num_nonnulls(event_id, week) = 1", name="about"),
        Index("ix_start_notes_company_id", "company_id"),
    )

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    lineup_id: Mapped[int] = mapped_column(ForeignKey("lineups.id"))
    event_id: Mapped[int | None] = mapped_column(ForeignKey("earnings_events.id"))
    week: Mapped[date | None]  # The last session before the question would have been asked.
    reason: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    # What the owner would have to agree to.
    agree_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    noted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class DecidedIdea(Base):
    """What the owner thinks of the idea of a look back. The latest row counts."""

    __tablename__ = "idea_decisions"
    __table_args__ = (
        one_of("decision", IdeaDecision),
        Index("ix_idea_decisions_look_back_id", "look_back_id"),
    )

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    look_back_id: Mapped[int] = mapped_column(ForeignKey("look_backs.id"))
    decision: Mapped[str] = mapped_column(String(20))
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
