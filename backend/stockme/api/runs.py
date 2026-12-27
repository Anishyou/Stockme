from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer, joinedload, selectinload

from stockme.api.chat import get_desk
from stockme.api.market_schemas import show_market
from stockme.api.same_reading import documents_of
from stockme.api.saved_teams import show_made_from
from stockme.api.schemas import (
    AskedCloseOut,
    DocumentIn,
    DocumentOut,
    ForecastOut,
    LeftOutBecause,
    LeftOutDocument,
    RunAgentOut,
    RunIn,
    RunOut,
    ScoringOut,
    VoteOut,
)
from stockme.chat.desk import Desk
from stockme.chat.estimate import AskPrices, DocumentSize, Estimate, estimate, named_papers
from stockme.chat.phrases import exact
from stockme.config import Settings
from stockme.db import Session, one_moment
from stockme.forecasting.instructions import read_instructions
from stockme.forecasting.monthly import only_free, refuse_run
from stockme.forecasting.pipeline import reads_earlier_report
from stockme.forecasting.prompts import PROMPT_VERSION
from stockme.forecasting.repeats import foresee_counting
from stockme.forecasting.runner import Runner
from stockme.lab.counting import LeftOut, Scored, judge_forecasts
from stockme.lab.made_from import load_made_from
from stockme.lab.records import load_event, version_key
from stockme.markets import MarketPrice
from stockme.models import (
    AgentCall,
    AgentState,
    Country,
    EarningsEvent,
    Forecast,
    Lineup,
    PriceQuestion,
    Question,
    ReportMark,
    Role,
    Run,
    RunAgent,
    RunDocument,
    RunStatus,
    SubjectKind,
    Vote,
)
from stockme.providers import split_model
from stockme.questions.calendar import EXCHANGES
from stockme.sources.documents import Stored, StoredText, choose_documents, load_documents
from stockme.sources.finnhub_earnings import reported_already
from stockme.sources.own_reports import BY_HAND, NOT_READ_BY_THEM
from stockme.sources.price_history import PastPrices, price_history

router = APIRouter(tags=["runs"])

Readable = DocumentIn | StoredText | PastPrices | RunDocument


def get_settings_in_use(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_runner(request: Request) -> Runner:
    runner: Runner = request.app.state.runner
    return runner


@dataclass(frozen=True)
class Reading:
    """What a run gets to read."""

    documents: Sequence[tuple[Readable, ReportMark | None]]
    nothing_to_compare: str | None  # Why no two of them are reports to compare.
    left_out: list[LeftOutDocument] = field(default_factory=list)

    @classmethod
    def of_run(cls, copied: Sequence[RunDocument]) -> "Reading":
        documents = [(d, ReportMark(d.report) if d.report else None) for d in copied]
        found = any(report for _, report in documents)
        return cls(documents, None if found else NOT_READ_BY_THEM)


SettingsInUse = Annotated[Settings, Depends(get_settings_in_use)]
CurrentRunner = Annotated[Runner, Depends(get_runner)]
CurrentDesk = Annotated[Desk, Depends(get_desk)]


def refuse_other_websites(request: Request, settings: SettingsInUse) -> None:
    """For requests without a JSON body, which browsers send without asking first (CORS)."""
    origin = request.headers.get("origin")
    own = f"{request.url.scheme}://{request.headers.get('host')}"
    if origin is not None and origin not in (settings.frontend_origin, own):
        raise HTTPException(403, "Other websites may not do this")


@router.post("/events/{event_id}/runs", status_code=202)
async def start_run(
    event_id: int,
    body: RunIn,
    session: Session,
    settings: SettingsInUse,
    runner: CurrentRunner,
    desk: CurrentDesk,
) -> RunOut:
    event = await session.get(EarningsEvent, event_id, options=[joinedload(EarningsEvent.company)])
    if event is None:
        raise HTTPException(404, "No event with this id")
    ready = await check_request(session, body, settings, runner)

    # The database's clock also decides whether a forecast is in time.
    now = await database_clock(session)
    if event.report_at <= now:
        raise HTTPException(409, "The report time has passed, so this can no longer be forecast")
    if refusal := await reported_already(session, event, now):
        raise HTTPException(409, refusal)
    run = Run(
        event_id=event.id,
        prompt_version=PROMPT_VERSION,
        eps_estimate=event.eps_estimate,
        eps_basis=event.eps_basis,
        currency=event.currency,
        started_at=now,
    )
    return await begin(session, run, body, ready, event, runner, desk.ask_prices)


@dataclass(frozen=True)
class Ready:
    """A request whose lineup and budget are in order."""

    lineup: Lineup
    budget: Decimal
    own_budget: bool  # Lower than RUN_BUDGET_USD, as the request wants it.


async def database_clock(session: AsyncSession) -> datetime:
    now: datetime = (await session.scalars(select(func.clock_timestamp()))).one()
    return now


async def check_request(
    session: AsyncSession, body: RunIn, settings: Settings, runner: Runner
) -> Ready:
    lineup = await session.get(Lineup, body.lineup_id, options=[selectinload(Lineup.agents)])
    if lineup is None:
        raise HTTPException(404, "No team with this id")
    budget = settings.run_budget_usd if body.budget_usd is None else body.budget_usd
    if budget > settings.run_budget_usd:
        raise HTTPException(
            422,
            f"A run may spend at most {exact(settings.run_budget_usd)}, the limit per run in the "
            "settings",
        )
    needed = {split_model(agent.model)[0] for agent in lineup.agents}
    if missing := sorted(needed - runner.tools.providers.keys()):
        raise HTTPException(409, f"No API key is set for: {', '.join(missing)}")
    return Ready(lineup, budget, own_budget=budget < settings.run_budget_usd)


async def begin(
    session: AsyncSession,
    run: Run,
    body: RunIn,
    ready: Ready,
    subject: EarningsEvent | PriceQuestion,
    runner: Runner,
    ask_prices: AskPrices,
) -> RunOut:
    """The same for every kind of question: documents, whether the money would be well spent, the
    monthly budget, and off it goes. `run` says which prompts its agents get."""
    roles = {Role(agent.role) for agent in ready.lineup.agents}
    if body.documents_of_run is not None:
        reading = Reading.of_run(await documents_of(session, body.documents_of_run, subject.id))
    else:
        reading = await gather_documents(
            session, body.documents, subject.company_id, run.started_at, roles
        )
    models = {agent.model for agent in ready.lineup.agents}
    free = only_free(models, runner.tools.providers)
    # Worked out before it is this start's turn, because a price list can be slow.
    price = None if free else await foresee_cost(ready, subject, reading, ask_prices)
    if refusal := await refuse_run(session, models, ready.budget, runner.tools.providers):
        raise HTTPException(409, refusal)
    if price is not None:
        await refuse_waste(session, body, subject, price)
    run.lineup_id = ready.lineup.id
    run.status = RunStatus.RUNNING
    run.budget_usd = ready.budget
    run.documents = [
        RunDocument(
            name=f"D{number}",
            title=document.title,
            url=str(document.url),
            published_at=document.published_at,
            text=document.text,
            report=report,
        )
        for number, (document, report) in enumerate(reading.documents, start=1)
    ]
    run.left_out = [document.model_dump(mode="json") for document in reading.left_out]
    run.agents = [
        RunAgent(
            agent_id=agent.id,
            state=AgentState.WAITING,
            reason=reading.nothing_to_compare if agent.role == Role.CHANGES else None,
        )
        for agent in ready.lineup.agents
    ]
    session.add(run)
    await session.commit()
    runner.start(run.id)
    return await read_run(session, run.id)


async def foresee_cost(
    ready: Ready,
    subject: EarningsEvent | PriceQuestion,
    reading: Reading,
    ask_prices: AskPrices,
) -> Estimate:
    sizes = [
        DocumentSize.of(document.text, document.title, str(document.url), report)
        for document, report in reading.documents
    ]
    agents = Counter((Role(agent.role), agent.model) for agent in ready.lineup.agents)
    return await estimate(
        agents,
        subject,
        named_papers(sizes, nothing_to_compare=reading.nothing_to_compare),
        ask_prices,
        ready.budget,
        own_budget=ready.own_budget,
        instructions=read_instructions(ready.lineup.instructions),
    )


async def refuse_waste(
    session: AsyncSession, body: RunIn, subject: EarningsEvent | PriceQuestion, price: Estimate
) -> None:
    """Stops a start that would most likely spend its money for nothing. It has to be this
    start's turn, so that no other run of the same lineup begins meanwhile."""
    if refusal := price.refused or price.too_dear:
        raise HTTPException(409, refusal)
    if body.confirm_unscored:
        return
    counting = await foresee_counting(
        session, subject, body.lineup_id, free=False, usual_usd=price.usual_usd
    )
    if counting and counting.needs_confirmation:
        raise HTTPException(409, f"{counting.text} To start it all the same, send confirm_unscored")


def _left_out(document: Stored, because: LeftOutBecause) -> LeftOutDocument:
    return LeftOutDocument(
        title=document.title,
        url=document.url,
        published_at=document.published_at,
        because=because,
    )


async def gather_documents(
    session: AsyncSession,
    given: list[DocumentIn] | None,
    company_id: int,
    now: datetime,
    roles: Collection[Role],
) -> Reading:
    """Those of the request, or else the stored ones, with those that did not fit. Both with how
    the share price moved, so that all runs know the same about it."""
    if given is not None:
        late = [str(n) for n, d in enumerate(given, start=1) if d.published_at > now]
        if late:
            raise HTTPException(
                422,
                "Agents must not see the future. Dated after the start of this run: "
                f"document {', '.join(late)}",
            )
        history = await price_history(session, company_id, now)
        read: list[Readable] = [*given, *([history] if history else [])]
        return Reading([(document, None) for document in read], BY_HAND)

    choice = await choose_documents(session, company_id, now)
    if refusal := choice.refusal:
        raise HTTPException(409, refusal)
    with_earlier = reads_earlier_report(roles)
    documents = await load_documents(session, choice, with_earlier=with_earlier)
    too_long = [_left_out(one, LeftOutBecause.TOO_LONG) for one in choice.left_out]
    not_theirs = [
        _left_out(one, LeftOutBecause.EARLIER_REPORT)
        for one in choice.earlier
        # Nobody expects an older one.
        if not with_earlier and one.published_at > choice.since
    ]
    left_out = [*not_theirs, *too_long]
    return Reading(documents, choice.nothing_to_compare, left_out)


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
