from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from stockme.db import SessionFactory
from stockme.models import EarningsEvent, Question, Role, Run, RunAgent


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


@dataclass(frozen=True)
class Claim:
    text: str
    document: str
    role: Role


@dataclass(frozen=True)
class Case:
    """What the forecast is about, as it stood when the run started."""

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
class Plan:
    run_id: int
    lineup_id: int
    budget_usd: Decimal
    case: Case
    agents: tuple[Agent, ...]
    documents: tuple[Document, ...]


async def load_plan(sessions: SessionFactory, run_id: int) -> Plan:
    query = (
        select(Run)
        .where(Run.id == run_id)
        .options(
            joinedload(Run.event).joinedload(EarningsEvent.company),
            selectinload(Run.documents),
            selectinload(Run.agents).joinedload(RunAgent.agent),
        )
    )
    async with sessions() as session:
        run = (await session.scalars(query)).one()
    company = run.event.company
    return Plan(
        run_id=run.id,
        lineup_id=run.lineup_id,
        budget_usd=run.budget_usd,
        case=Case(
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
        ),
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
            Document(d.name, d.title, d.url, d.published_at, d.text) for d in run.documents
        ),
    )
