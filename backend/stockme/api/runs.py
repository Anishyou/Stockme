from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer, joinedload, selectinload

from stockme.api.chat import get_desk
from stockme.api.market_schemas import show_market
from stockme.api.saved_teams import show_made_from
from stockme.api.schemas import (
    AskedCloseOut,
    DocumentOut,
    ForecastOut,
    LeftOutDocument,
    RunAgentOut,
    RunIn,
    RunOut,
    ScoringOut,
    VoteOut,
)
from stockme.api.starting import Starter, start_on_report
from stockme.chat.desk import Desk
from stockme.config import Settings
from stockme.db import Session, one_moment
from stockme.forecasting.obstacles import CannotStart
from stockme.forecasting.runner import Runner
from stockme.lab.counting import LeftOut, Scored, judge_forecasts
from stockme.lab.made_from import load_made_from
from stockme.lab.records import load_event, version_key
from stockme.markets import MarketPrice
from stockme.models import (
    AgentCall,
    Country,
    Forecast,
    PriceQuestion,
    Question,
    Run,
    RunAgent,
    RunDocument,
    RunStatus,
    SubjectKind,
    Vote,
)
from stockme.questions.calendar import EXCHANGES

router = APIRouter(tags=["runs"])


def get_settings_in_use(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_runner(request: Request) -> Runner:
    runner: Runner = request.app.state.runner
    return runner


SettingsInUse = Annotated[Settings, Depends(get_settings_in_use)]
CurrentRunner = Annotated[Runner, Depends(get_runner)]
CurrentDesk = Annotated[Desk, Depends(get_desk)]


def get_starter(settings: SettingsInUse, runner: CurrentRunner, desk: CurrentDesk) -> Starter:
    return Starter(runner, desk.ask_prices, settings.run_budget_usd)


CurrentStarter = Annotated[Starter, Depends(get_starter)]


def refuse_other_websites(request: Request, settings: SettingsInUse) -> None:
    """For requests without a JSON body, which browsers send without asking first (CORS)."""
    origin = request.headers.get("origin")
    own = f"{request.url.scheme}://{request.headers.get('host')}"
    if origin is not None and origin not in (settings.frontend_origin, own):
        raise HTTPException(403, "Other websites may not do this")


@router.post("/events/{event_id}/runs", status_code=202)
async def start_run(
    event_id: int, body: RunIn, session: Session, starter: CurrentStarter
) -> RunOut:
    return await read_run(session, await start_on_report(session, event_id, body, starter))


async def refuse_to_start(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, CannotStart)  # noqa: S101  (registered for this type)
    return JSONResponse({"detail": str(error)}, error.status)


@router.get("/runs/{run_id}")
async def show_run(run_id: int, session: Session, runner: CurrentRunner) -> RunOut:
    # Asked first. The other way round, a price saved in between would look forgotten.
    working = runner.is_working(run_id)
    await one_moment(session)
    return await read_run(session, run_id, working=working)


@router.post("/runs/{run_id}/cancel", dependencies=[Depends(refuse_other_websites)])
async def cancel_run(run_id: int, session: Session, runner: CurrentRunner) -> RunOut:
    cancelled = await session.scalar(
        update(Run)
        .where(Run.id == run_id, Run.status == RunStatus.RUNNING)
        .values(status=RunStatus.CANCELLED, finished_at=func.clock_timestamp())
        .returning(Run.id)
    )
    await session.commit()
    if cancelled is not None:
        await runner.stop(run_id)
    run = await read_run(session, run_id)
    if run.status != RunStatus.CANCELLED:
        raise HTTPException(409, f"This run has already ended, its status is {run.status}")
    return run


async def read_run(session: AsyncSession, run_id: int, *, working: bool = False) -> RunOut:
    # The run comes first: once it reads as done, its forecasts are there as well.
    run = await session.scalar(
        select(Run)
        .where(Run.id == run_id)
        .options(
            joinedload(Run.event),
            joinedload(Run.price_question).joinedload(PriceQuestion.company),
            selectinload(Run.documents).options(defer(RunDocument.text)),
            selectinload(Run.agents).joinedload(RunAgent.agent),
        )
        .execution_options(populate_existing=True)
    )
    if run is None:
        raise HTTPException(404, "No run with this id")
    costs = {
        agent_id: (calls, cost, open_)
        for agent_id, calls, cost, open_ in await session.execute(
            select(
                AgentCall.agent_id,
                func.count(),
                func.coalesce(func.sum(AgentCall.cost_usd), 0),
                func.coalesce(
                    func.sum(AgentCall.reserved_usd).filter(AgentCall.cost_usd.is_(None)), 0
                ),
            )
            .where(AgentCall.run_id == run_id)
            .group_by(AgentCall.agent_id)
        )
    }
    forecasts = (
        await session.scalars(
            select(Forecast)
            .where(Forecast.run_id == run_id)
            .options(selectinload(Forecast.votes).joinedload(Vote.agent))
            .order_by(Forecast.id)
        )
    ).all()
    # A run that still works is asked about all the time and has nothing to score.
    scorings = await load_scorings(session, run.event_id) if forecasts else {}
    markets = {
        price.forecast_id: price
        for price in await session.scalars(
            select(MarketPrice)
            .join(Forecast, Forecast.id == MarketPrice.forecast_id)
            .where(Forecast.run_id == run_id)
        )
    }
    made_from = await load_made_from(session, [run.lineup_id])
    nothing = (0, Decimal(0), Decimal(0))
    return RunOut(
        id=run.id,
        event_id=run.event_id,
        kind=SubjectKind.PRICE if run.price_question else SubjectKind.EARNINGS,
        price_question=(
            AskedCloseOut.model_validate(run.price_question) if run.price_question else None
        ),
        lineup_id=run.lineup_id,
        prompt_version=run.prompt_version,
        version=run.prompt_version and version_key(run.lineup_id, run.prompt_version),
        made_from=show_made_from(made_from.get(run.lineup_id)),
        by_itself=run.by_itself,
        status=RunStatus(run.status),
        error=run.error,
        started_at=run.started_at,
        finished_at=run.finished_at,
        budget_usd=run.budget_usd,
        spent_usd=sum((cost for _, cost, _ in costs.values()), Decimal(0)),
        reserved_usd=sum((open_ for _, _, open_ in costs.values()), Decimal(0)),
        documents=[DocumentOut.model_validate(document) for document in run.documents],
        left_out=(
            None
            if run.left_out is None
            else [LeftOutDocument.model_validate(document) for document in run.left_out]
        ),
        agents=[
            show_agent(agent, *costs.get(agent.agent_id, nothing)[:2])
            for agent in sorted(run.agents, key=lambda a: a.agent.position)
        ],
        forecasts=[
            show_forecast(
                forecast,
                # A report can have moved since. The deadline of a price question cannot.
                forecast.locked_at < (run.event.report_at if run.event else forecast.report_at),
                scorings.get(forecast.id),
                markets.get(forecast.id),
                working,
                locked_during_trading(run.price_question, forecast.locked_at)
                if run.price_question
                else None,
            )
            for forecast in forecasts
        ],
    )


def locked_during_trading(question: PriceQuestion, locked_at: datetime) -> bool:
    """By the same clock as the price-only forecast of the Lab. Needs the company."""
    return EXCHANGES[Country(question.company.country)].is_open(locked_at)


async def load_scorings(session: AsyncSession, event_id: int) -> dict[int, ScoringOut]:
    """Of all forecasts of one subject, because only together they show which one was first."""
    return {
        forecast.id: show_scoring(judged)
        for records in await load_event(session, event_id)
        for forecast, judged in judge_forecasts(records)
    }


def show_scoring(judged: Scored | LeftOut) -> ScoringOut:
    if isinstance(judged, LeftOut):
        return ScoringOut(answer=None, call=None, not_scored_because=judged)
    return ScoringOut(answer=judged.event.outcome, call=judged.call, not_scored_because=None)


def show_agent(agent: RunAgent, calls: int, cost: Decimal) -> RunAgentOut:
    return RunAgentOut.model_validate(
        {
            "position": agent.agent.position,
            "role": agent.agent.role,
            "model": agent.agent.model,
            "state": agent.state,
            "claims": agent.claims,
            "claims_dropped": agent.claims_dropped,
            "reason": agent.reason,
            "calls": calls,
            "cost_usd": cost,
        }
    )


def show_forecast(
    forecast: Forecast,
    in_time: bool,
    scoring: ScoringOut | None,
    market: MarketPrice | None,
    working: bool,
    during_trading: bool | None,
) -> ForecastOut:
    return ForecastOut.model_validate(
        {
            **{name: getattr(forecast, name) for name in FORECAST_FIELDS},
            "locked_in_time": in_time,
            "locked_during_trading": during_trading,
            "index_name": forecast.index_name,
            "scoring": scoring,
            "votes": [
                VoteOut(
                    agent=vote.agent.position,
                    yes=vote.yes,
                    no=vote.no,
                    probability=vote.probability,
                )
                for vote in sorted(forecast.votes, key=lambda v: v.agent.position)
            ],
            "market": show_market(market, working=working)
            if forecast.question in (Question.EPS_BEAT, Question.CLOSES_ABOVE)
            else None,
        }
    )


FORECAST_FIELDS = ForecastOut.model_fields.keys() & Forecast.__table__.columns.keys()
