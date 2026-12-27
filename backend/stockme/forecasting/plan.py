from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from stockme.db import SessionFactory
from stockme.forecasting.instructions import Instruction, read_instructions
from stockme.models import (
    ChangeKind,
    Direction,
    EarningsEvent,
    Lineup,
    PriceQuestion,
    Question,
    ReportMark,
    Role,
    Run,
    RunAgent,
)


class RunStopped(Exception):
    """Ends a run without a forecast. The message is stored and shown."""


@dataclass(frozen=True)
class Agent:
    id: int
    position: int
    role: Role
    model: str

    def __str__(self) -> str:
        return f"Agent {self.position} ({self.role}, {self.model})"


@dataclass(frozen=True)
class Document:
    name: str
    title: str
    url: str
    published_at: datetime
    text: str
    report: ReportMark | None = None  # Set if it is one of two reports to compare.


@dataclass(frozen=True)
class Passage:
    text: str
    document: str


@dataclass(frozen=True)
class Change:
    """How the wording of a report differs from the one before it. One passage can be missing."""

    kind: ChangeKind
    direction: Direction
    before: Passage | None
    after: Passage | None


@dataclass(frozen=True)
class Claim:
    text: str
    document: str
    role: Role
    change: Change | None = None  # Only of the agent that compares two reports.


@dataclass(frozen=True)
class Case:
    """The report that the forecast is about, as it stood when the run started."""

    company: str
    ticker: str
    country: str
    index: str
    period: str
    eps_estimate: Decimal | None
    eps_basis: str
    currency: str
    report_at: datetime
    started_at: datetime

    @property
    def questions(self) -> tuple[Question, ...]:
        if self.eps_estimate is None:
            return (Question.BEATS_INDEX,)
        return (Question.EPS_BEAT, Question.BEATS_INDEX)


@dataclass(frozen=True)
class PriceCase:
    """The day and level that the forecast is about. They never change."""

    company: str
    ticker: str
    country: str
    day: date
    level: Decimal
    level_kind: str
    last_close: Decimal  # In the shares of that day, like the level.
    last_close_day: date
    currency: str
    horizon: str
    lock_before: datetime
    closes_at: datetime
    started_at: datetime

    @property
    def questions(self) -> tuple[Question, ...]:
        return (Question.CLOSES_ABOVE,)

    @property
    def sentence(self) -> str:
        return (
            f"Will {self.company} ({self.ticker}) close above {self.level:.4f} {self.currency} "
            f"on {self.day}?"
        )


def price_case(question: PriceQuestion, started_at: datetime) -> PriceCase:
    company = question.company
    return PriceCase(
        company=company.name,
        ticker=company.ticker,
        country=company.country,
        day=question.day,
        level=question.level,
        level_kind=question.level_kind,
        last_close=question.last_close,
        last_close_day=question.last_close_day,
        currency=question.currency,
        horizon=question.horizon,
        lock_before=question.lock_before,
        closes_at=question.closes_at,
        started_at=started_at,
    )


@dataclass(frozen=True)
class Plan:
    run_id: int
    lineup_id: int
    budget_usd: Decimal
    case: Case | PriceCase
    agents: tuple[Agent, ...]
    documents: tuple[Document, ...]
    instructions: tuple[Instruction, ...] = ()  # As they were saved with the lineup.


async def load_plan(sessions: SessionFactory, run_id: int) -> Plan:
    query = (
        select(Run)
        .where(Run.id == run_id)
        .options(
            joinedload(Run.event).joinedload(EarningsEvent.company),
            joinedload(Run.price_question).joinedload(PriceQuestion.company),
            selectinload(Run.documents),
            selectinload(Run.agents).joinedload(RunAgent.agent),
        )
    )
    told = select(Lineup.instructions).join(Run, Run.lineup_id == Lineup.id)
    async with sessions() as session:
        run = (await session.scalars(query)).one()
        instructions = (await session.scalars(told.where(Run.id == run_id))).one()
    return Plan(
        run_id=run.id,
        lineup_id=run.lineup_id,
        budget_usd=run.budget_usd,
        case=case_of(run),
        agents=tuple(
            sorted(
                (
                    Agent(a.agent.id, a.agent.position, Role(a.agent.role), a.agent.model)
                    for a in run.agents
                ),
                key=lambda agent: agent.position,
            )
        ),
        documents=tuple(
            Document(
                *(d.name, d.title, d.url, d.published_at, d.text),
                report=ReportMark(d.report) if d.report else None,
            )
            for d in run.documents
        ),
        instructions=read_instructions(instructions),
    )


def case_of(run: Run) -> Case | PriceCase:
    """Needs its event or price question, with the company."""
    if run.price_question:
        return price_case(run.price_question, run.started_at)
    if run.event is None or run.eps_basis is None:
        raise ValueError(f"Run {run.id} is about nothing that can be forecast")
    company = run.event.company
    return Case(
        company=company.name,
        ticker=company.ticker,
        country=company.country,
        index=company.home_index,
        period=run.event.period,
        eps_estimate=run.eps_estimate,
        eps_basis=run.eps_basis,
        currency=run.currency,
        report_at=run.event.report_at,
        started_at=run.started_at,
    )
