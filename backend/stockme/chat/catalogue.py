"""The chat's look at the database. Postgres itself refuses any change made through it."""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from stockme.db import SessionFactory
from stockme.forecasting.instructions import SavedTeam, load_team
from stockme.models import Company, EarningsEvent, LineupAgent
from stockme.questions.closes import Closes
from stockme.questions.ready import companies_ready
from stockme.sources.documents import Choice, choose_documents
from stockme.sources.price_history import PastPrices, price_history


@dataclass(frozen=True)
class CompanyEntry:
    id: int
    name: str
    ticker: str
    country: str

    def __str__(self) -> str:
        return f"{self.name} ({self.ticker}, {self.country})"


@dataclass(frozen=True)
class Report:
    event: EarningsEvent
    ahead: bool


class Catalogue:
    def __init__(self, sessions: SessionFactory, closes: Closes | None) -> None:
        self._sessions = sessions
        self._closes = closes

    async def companies(self) -> Sequence[CompanyEntry]:
        columns = (Company.id, Company.name, Company.ticker, Company.country)
        async with self.reading() as session:
            rows = await session.execute(select(*columns).order_by(Company.name, Company.id))
            return [CompanyEntry(*row) for row in rows]

    async def models(self) -> Sequence[str]:
        """Of all saved teams"""
        async with self.reading() as session:
            return (await session.scalars(select(LineupAgent.model).distinct())).all()

    async def team(self, lineup_id: int) -> SavedTeam | None:
        async with self.reading() as session:
            return await load_team(session, lineup_id)

    async def has_current_close(self, company_id: int) -> bool:
        async with self.reading() as session:
            now = (await session.scalars(select(func.clock_timestamp()))).one()
            company = await session.get(Company, company_id)
            return company is not None and company_id in await companies_ready(
                session, self._closes, [company], now
            )

    async def next_report(self, company_id: int) -> EarningsEvent | None:
        # The database's clock, because it also decides whether a run may start.
        query = (
            select(EarningsEvent)
            .options(joinedload(EarningsEvent.company))
            .where(
                EarningsEvent.company_id == company_id,
                EarningsEvent.report_at > func.clock_timestamp(),
            )
            .order_by(EarningsEvent.report_at, EarningsEvent.id)
            .limit(1)
        )
        async with self.reading() as session:
            return await session.scalar(query)

    async def report(self, event_id: int) -> Report | None:
        query = (
            select(EarningsEvent, EarningsEvent.report_at > func.clock_timestamp())
            .options(joinedload(EarningsEvent.company))
            .where(EarningsEvent.id == event_id)
        )
        async with self.reading() as session:
            row = (await session.execute(query)).one_or_none()
        return None if row is None else Report(row[0], row[1])

    async def stored_documents(self, company_id: int) -> Choice:
        """What a run without documents of its own would get now, without the texts."""
        async with self.reading() as session:
            now = (await session.scalars(select(func.clock_timestamp()))).one()
            return await choose_documents(session, company_id, now)

    async def price_history(self, company_id: int) -> PastPrices | None:
        """What a run gets beside its own documents."""
        async with self.reading() as session:
            now = (await session.scalars(select(func.clock_timestamp()))).one()
            return await price_history(session, company_id, now)

    @asynccontextmanager
    async def reading(self) -> AsyncIterator[AsyncSession]:
        async with self._sessions() as session:
            await session.execute(text("SET TRANSACTION READ ONLY"))
            yield session
