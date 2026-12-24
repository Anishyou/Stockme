import json
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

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
    BULL = "bull"
    BEAR = "bear"
    JUDGE = "judge"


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


def one_of(column: str, values: type[StrEnum]) -> CheckConstraint:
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


class EarningsEvent(Base):
    __tablename__ = "earnings_events"
    __table_args__ = (
        UniqueConstraint("company_id", "period", name="uq_earnings_events_company_period"),
        CheckConstraint("eps_basis IN ('gaap', 'ifrs', 'adjusted')", name="eps_basis"),
        # Postgres stores NaN in any numeric column, but nothing can be compared with it.
        CheckConstraint("eps_estimate <> 'NaN'", name="eps_estimate"),
        Index("ix_earnings_events_report_at", "report_at"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    period: Mapped[str] = mapped_column(String(7))
    report_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    eps_estimate: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    eps_basis: Mapped[str] = mapped_column(String(10))
    currency: Mapped[str] = mapped_column(String(3))
    # Whether a data source may change the value. False as soon as the owner sets it.
    report_at_follows_source: Mapped[bool] = mapped_column(server_default=false())
    eps_estimate_follows_source: Mapped[bool] = mapped_column(server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    company: Mapped[Company] = relationship(back_populates="events")


class Result(Base):
    """What happened after a report: facts, never a yes or no.

    Rows never change. A correction is another row with the next number and a reason,
    and the highest number counts.
    """

    __tablename__ = "results"
    __table_args__ = (
        UniqueConstraint("event_id", "question", "number", name="uq_results_event_question_number"),
        one_of("question", Question),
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
    """A saved set of agents. Triggers refuse any change, because votes refer to it."""

    __tablename__ = "lineups"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    agents: Mapped[list["LineupAgent"]] = relationship(order_by="LineupAgent.position")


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
    """One lineup working on one event. The estimate is the one its agents are shown."""

    __tablename__ = "runs"
    __table_args__ = (one_of("status", RunStatus), Index("ix_runs_event_id", "event_id"))

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("earnings_events.id"))
    lineup_id: Mapped[int] = mapped_column(ForeignKey("lineups.id"))
    # Which prompts its agents are given. Empty for runs from before this was kept that
    # never called a model.
    prompt_version: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10))
    error: Mapped[str | None] = mapped_column(Text)
    budget_usd: Mapped[Decimal] = mapped_column(Numeric(14, 8))
    eps_estimate: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    eps_basis: Mapped[str] = mapped_column(String(10))
    currency: Mapped[str] = mapped_column(String(3))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    event: Mapped[EarningsEvent] = relationship()
    documents: Mapped[list["RunDocument"]] = relationship(order_by="RunDocument.id")
    agents: Mapped[list["RunAgent"]] = relationship()


class RunDocument(Base):
    __tablename__ = "run_documents"
    __table_args__ = (UniqueConstraint("run_id", "name", name="uq_run_documents_run_name"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    name: Mapped[str] = mapped_column(String(12))  # What claims call it, such as D1.
    title: Mapped[str] = mapped_column(String(300))
    url: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    text: Mapped[str] = mapped_column(Text)


class RunAgent(Base):
    """How far one agent is in one run, and what came of it."""

    __tablename__ = "run_agents"
    __table_args__ = (one_of("state", AgentState),)

    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), primary_key=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("lineup_agents.id"), primary_key=True)
    state: Mapped[str] = mapped_column(String(10))
    claims: Mapped[list[dict[str, str]]] = mapped_column(JSONB, server_default=text("'[]'"))
    claims_dropped: Mapped[int] = mapped_column(server_default=text("0"))
    reason: Mapped[str | None] = mapped_column(Text)  # A judge's own explanation.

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
            "digest = encode(sha256(convert_to(statement, 'UTF8')), 'hex')", name="digest"
        ),
        Index("ix_forecasts_event_id", "event_id"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"))
    event_id: Mapped[int] = mapped_column(ForeignKey("earnings_events.id"))
    question: Mapped[str] = mapped_column(String(20))
    median: Mapped[Decimal] = mapped_column(Numeric(7, 6))  # The one that counts.
    geometric_mean: Mapped[Decimal] = mapped_column(Numeric(7, 6))
    mean: Mapped[Decimal] = mapped_column(Numeric(7, 6))
    # Score against these, never against the event, which can still be edited.
    eps_estimate: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    eps_basis: Mapped[str] = mapped_column(String(10))
    currency: Mapped[str] = mapped_column(String(3))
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
