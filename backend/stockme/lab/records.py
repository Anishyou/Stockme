"""Reads everything the Lab needs about one question, in a fixed number of queries."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import JSONB, distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.models import (
    AgentCall,
    Company,
    EarningsEvent,
    Forecast,
    Lineup,
    LineupAgent,
    Question,
    Result,
    Run,
    Vote,
)


@dataclass(frozen=True, slots=True)
class Asked:
    """What exactly a forecast was about. Different values are different questions.

    `measure` is the basis and currency of the EPS, or the name of the index.
    """

    measure: tuple[str, ...]
    estimate: Decimal | None = None  # Only for eps_beat.


@dataclass(frozen=True, slots=True)
class KnownResult:
    """The newest result of one event.

    `value` is the reported EPS or the change of the share price, and `index_change`
    is empty for eps_beat. `asked_by_event` is empty if the event had no estimate.
    """

    event_id: int
    country: str
    reported_at: datetime
    measure: tuple[str, ...]
    value: Decimal
    index_change: Decimal | None
    asked_by_event: Asked | None


@dataclass(frozen=True, slots=True)
class LockedForecast:
    id: int
    event_id: int
    version: str
    lineup_id: int
    asked: Asked
    median: float
    geometric_mean: float
    mean: float
    locked_at: datetime
    locked_in_time: bool


@dataclass(frozen=True, slots=True)
class Version:
    """A lineup together with the prompt version of its runs, and what those runs cost."""

    lineup_id: int
    lineup_name: str
    prompt_version: str
    runs: int
    cost_usd: Decimal

    @property
    def key(self) -> str:
        return version_key(self.lineup_id, self.prompt_version)


@dataclass(frozen=True, slots=True)
class Records:
    versions: Sequence[Version]  # Newest first.
    forecasts: Sequence[LockedForecast]  # In the order in which they were locked.
    results: Mapping[int, KnownResult]  # By event.


@dataclass(frozen=True, slots=True)
class JudgeAnswer:
    forecast_id: int
    model: str
    probability: float


def version_key(lineup_id: int, prompt_version: str) -> str:
    return f"{lineup_id}:{prompt_version}"


# The prompt version stands with the calls. All calls of a run share one, because no run
# outlives the process that started it.
RUN_PROMPTS = (
    select(
        AgentCall.run_id,
        func.min(AgentCall.prompt_version).label("prompt_version"),
        func.coalesce(func.sum(AgentCall.cost_usd), 0).label("cost_usd"),
    )
    .group_by(AgentCall.run_id)
    .subquery()
)


async def one_moment(session: AsyncSession) -> None:
    """All queries that follow see the same state, even if a forecast is locked meanwhile."""
    await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})


async def load_records(session: AsyncSession, question: Question) -> Records:
    return Records(
        versions=await _versions(session),
        forecasts=await _forecasts(session, question),
        results=await _results(session, question),
    )


async def _versions(session: AsyncSession) -> list[Version]:
    # Runs that ended before their first call used no prompt, so they belong to no version.
    rows = await session.execute(
        select(
            Run.lineup_id,
            Lineup.name,
            RUN_PROMPTS.c.prompt_version,
            func.count(),
            func.sum(RUN_PROMPTS.c.cost_usd),
        )
        .join(Lineup, Lineup.id == Run.lineup_id)
        .join(RUN_PROMPTS, RUN_PROMPTS.c.run_id == Run.id)
        .group_by(Run.lineup_id, Lineup.name, RUN_PROMPTS.c.prompt_version)
        .order_by(func.min(Run.id).desc())
    )
    return [Version(*row) for row in rows]


async def _forecasts(session: AsyncSession, question: Question) -> list[LockedForecast]:
    query = (
        select(
            Forecast.id,
            Forecast.event_id,
            Run.lineup_id,
            RUN_PROMPTS.c.prompt_version,
            Forecast.median,
            Forecast.geometric_mean,
            Forecast.mean,
            Forecast.eps_estimate,
            Forecast.eps_basis,
            Forecast.currency,
            Forecast.locked_at,
            # The report time as it stands now, like `locked_in_time` everywhere else.
            (Forecast.locked_at < EarningsEvent.report_at).label("in_time"),
        )
        .join(Run, Run.id == Forecast.run_id)
        .join(RUN_PROMPTS, RUN_PROMPTS.c.run_id == Run.id)
        .join(EarningsEvent, EarningsEvent.id == Forecast.event_id)
        .where(Forecast.question == question)
        .order_by(Forecast.locked_at, Forecast.id)
    )
    if question == Question.BEATS_INDEX:
        # Only the statement says which index the judges were asked about. The company
        # may have another home by now.
        query = query.add_columns(
            Forecast.statement.cast(JSONB)["index"].astext.label("index_name")
        )
    return [
        LockedForecast(
            id=row.id,
            event_id=row.event_id,
            version=version_key(row.lineup_id, row.prompt_version),
            lineup_id=row.lineup_id,
            asked=(
                Asked((row.eps_basis, row.currency), row.eps_estimate)
                if question == Question.EPS_BEAT
                else Asked((row.index_name,))
            ),
            median=float(row.median),
            geometric_mean=float(row.geometric_mean),
            mean=float(row.mean),
            locked_at=row.locked_at,
            locked_in_time=row.in_time,
        )
        for row in await session.execute(query)
    ]


async def _results(session: AsyncSession, question: Question) -> dict[int, KnownResult]:
    rows = await session.execute(
        select(Result, EarningsEvent.report_at, Company.country)
        .join(EarningsEvent, EarningsEvent.id == Result.event_id)
        .join(Company, Company.id == EarningsEvent.company_id)
        .where(Result.question == question)
        .ext(distinct_on(Result.event_id))
        .order_by(Result.event_id, Result.number.desc())
    )
    return {
        result.event_id: _known(result, country, report_at) for result, report_at, country in rows
    }


def _known(result: Result, country: str, report_at: datetime) -> KnownResult:
    # The database makes sure that the facts of each question are complete.
    asked: Asked | None
    measure: tuple[str, ...]
    if result.question == Question.EPS_BEAT:
        measure = (str(result.eps_basis), str(result.currency))
        value = result.reported_eps
        asked = None
        if result.event_eps_estimate is not None:
            asked = Asked(
                (str(result.event_eps_basis), str(result.event_currency)),
                result.event_eps_estimate,
            )
    else:
        measure = (str(result.index_name),)
        value = result.share_change_pct
        asked = Asked(measure)
    if value is None:
        raise ValueError(f"Result {result.id} has no facts")
    return KnownResult(
        event_id=result.event_id,
        country=country,
        reported_at=report_at,
        measure=measure,
        value=value,
        index_change=result.index_change_pct,
        asked_by_event=asked,
    )


async def load_answers(
    session: AsyncSession, question: Question, lineup_id: int | None
) -> list[JudgeAnswer]:
    """What each judge said, by its position in the panel."""
    query = (
        select(Vote.forecast_id, LineupAgent.model, Vote.probability)
        .join(Forecast, Forecast.id == Vote.forecast_id)
        .join(LineupAgent, LineupAgent.id == Vote.agent_id)
        .where(Forecast.question == question)
        .order_by(Vote.forecast_id, LineupAgent.position)
    )
    if lineup_id is not None:
        query = query.where(LineupAgent.lineup_id == lineup_id)
    return [
        JudgeAnswer(forecast_id, model, float(probability))
        for forecast_id, model, probability in await session.execute(query)
    ]
