"""Will the share close above a level on a day? See docs/specs/022-price-questions.md."""

from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import Select, String, case, func, select, type_coerce
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from stockme.api.chat import get_desk, show_estimate, show_reading
from stockme.api.companies import Limit, Offset
from stockme.api.event_schemas import EventRunOut
from stockme.api.events import runs_about
from stockme.api.price_schemas import (
    MarketQuestionOut,
    MarketQuestionsOut,
    PriceQuestionIn,
    PriceQuestionOut,
    PriceResultOut,
    PriceState,
    RecheckIn,
    RecheckOut,
    RunCostOut,
)
from stockme.api.runs import CurrentRunner, SettingsInUse, begin, check_request, database_clock
from stockme.api.schemas import AskedCloseOut, CompanyOut, RunIn
from stockme.api.source_schemas import RunStarted
from stockme.chat.desk import Desk
from stockme.chat.estimate import Estimate, estimate, stored_papers
from stockme.db import TOO_LATE_TO_ASK, UNIQUE_VIOLATION, Session, error_code, one_moment
from stockme.forecasting.monthly import foresee_refusal
from stockme.forecasting.obstacles import BlockedBy, Obstacle
from stockme.forecasting.price_prompts import PRICE_PROMPT_VERSION
from stockme.markets import Polymarket
from stockme.models import (
    Company,
    Country,
    Forecast,
    LevelKind,
    Lineup,
    PriceQuestion,
    PriceResult,
    Role,
    Run,
    RunStatus,
)
from stockme.providers import Providers, split_model
from stockme.questions.calendar import EXCHANGES
from stockme.questions.closes import Closes, ClosingPrice
from stockme.questions.recorder import Recorded, Recorder
from stockme.questions.terms import CannotAsk, is_fresh, set_terms, usual_day
from stockme.sources.client import SourceError
from stockme.sources.documents import choose_documents

router = APIRouter(tags=["price questions"])

NO_PRICES = "No source of daily prices is set up, so there is neither a last close nor a result"
TOO_LATE = "The deadline of this question has passed, so it can no longer be forecast"
SPLITS_UNKNOWN = (
    "The stored prices do not say for sure whether the shares were split between the last close "
    "and the day asked about, so nothing was recorded. A result from before stays as it is. After "
    "a rise or fall by more than about a third, this is ordinary: if it was no split, the result "
    "is recorded about a week later by itself. It also happens with days that are about a year "
    "old, because their prices are no longer renewed."
)
# A level ten times as high is a slip of the hand, or prices from before a split.
FURTHEST_LEVEL = 10
HELD_BACK = (
    "Prices are held back until a forecast is locked, so that nobody chooses or judges a "
    "question by them."
)


def get_closes(request: Request) -> Closes:
    closes: Closes | None = request.app.state.closes
    if closes is None:
        raise HTTPException(409, NO_PRICES)
    return closes


KnownCloses = Annotated[Closes, Depends(get_closes)]


async def find_company(session: AsyncSession, company_id: int) -> Company:
    company = await session.get(Company, company_id)
    if company is None:
        raise HTTPException(404, "No company with this id")
    return company


async def find_question(session: AsyncSession, question_id: int) -> PriceQuestion:
    question = await session.get(
        PriceQuestion, question_id, options=[joinedload(PriceQuestion.company)]
    )
    if question is None:
        raise HTTPException(404, "No price question with this id")
    return question


def questions_with_state() -> Select[PriceQuestion, str]:
    """As for events, all in one query."""
    q = PriceQuestion
    answered = select(PriceResult.id).where(PriceResult.question_id == q.id).exists()
    locked = select(Forecast.id).where(Forecast.event_id == q.id).exists()
    at_work = select(Run.id).where(Run.event_id == q.id, Run.status == RunStatus.RUNNING).exists()
    state = case(  # The first that fits.
        (answered, PriceState.RESULT_RECORDED),
        (q.closes_at <= func.now(), PriceState.RESULT_MISSING),
        (locked, PriceState.LOCKED),
        (q.lock_before <= func.now(), PriceState.TOO_LATE),
        (at_work, PriceState.RUNNING),
        else_=PriceState.NO_FORECAST,
    )
    return select(q, type_coerce(state, String)).options(joinedload(q.company))


def show_question(question: PriceQuestion, state: str) -> PriceQuestionOut:
    return PriceQuestionOut(
        **dict(AskedCloseOut.model_validate(question)),
        company=CompanyOut.model_validate(question.company),
        state=PriceState(state),
    )


@router.post("/companies/{company_id}/price-questions", status_code=201)
async def add_price_question(
    company_id: int, body: PriceQuestionIn, session: Session, closes: KnownCloses
) -> PriceQuestionOut:
    """It never changes afterwards. The same company, day and level exist once."""
    company = await find_company(session, company_id)
    exchange = EXCHANGES[Country(company.country)]
    now = await database_clock(session)
    last = await _last_close(session, closes, company, now)
    last_close = last.close.quantize(Decimal("0.0001"))
    level = last_close if body.level is None else body.level
    kind = LevelKind.LAST_CLOSE if level == last_close else LevelKind.CHOSEN
    try:
        day = usual_day(exchange, last.day, body.horizon) if body.horizon else body.day
        assert day is not None  # noqa: S101  (the request names one of the two)
        terms = set_terms(exchange, day, now, last.day if kind is LevelKind.LAST_CLOSE else None)
    except CannotAsk as problem:
        raise HTTPException(422, str(problem)) from None

    if not last_close / FURTHEST_LEVEL <= level <= last_close * FURTHEST_LEVEL:
        raise HTTPException(
            422,
            f"The level is more than {FURTHEST_LEVEL} times away from the last close, "
            f"{last_close} {last.currency} on {last.day}",
        )
    question = PriceQuestion(
        company=company,
        day=terms.day,
        level=level,
        level_kind=kind,
        last_close=last_close,
        last_close_day=last.day,
        currency=last.currency,
        horizon=terms.horizon,
        lock_before=terms.lock_before,
        closes_at=terms.closes_at,
    )
    session.add(question)
    try:
        await session.commit()
    except DBAPIError as error:
        await session.rollback()
        if error_code(error) == TOO_LATE_TO_ASK:
            raise HTTPException(409, TOO_LATE) from error
        if error_code(error) != UNIQUE_VIOLATION:
            raise
        same = await session.scalar(
            select(PriceQuestion.id).filter_by(company_id=company_id, day=day, level=level)
        )
        raise HTTPException(
            409, f"This question has been asked already. It is number {same}"
        ) from error
    return await show_price_question(question.id, session)


async def _last_close(
    session: AsyncSession, closes: Closes, company: Company, now: datetime
) -> ClosingPrice:
    exchange = EXCHANGES[Country(company.country)]
    last = await closes.latest_close(session, company)
    if last is None:
        raise HTTPException(
            409, f"No closing price of {company.name} is known yet. Collect its data first"
        )
    try:
        fresh = is_fresh(exchange, last.day, now)
    except CannotAsk as problem:
        raise HTTPException(422, str(problem)) from None
    if not fresh:
        raise HTTPException(
            409,
            f"The last known close of {company.name} is from {last.day}, which is too old to ask "
            "who goes up from here. Collect its data first",
        )
    if last.currency != exchange.currency:
        raise HTTPException(
            409, f"The last close is in {last.currency}, not in {exchange.currency}"
        )
    return last


@router.get("/price-questions")
async def list_price_questions(
    session: Session,
    company_id: int | None = None,
    upcoming: bool = False,
    limit: Limit = 100,
    offset: Offset = 0,
) -> list[PriceQuestionOut]:
    """By the day that they are about. With `upcoming`, only those that can still be forecast."""
    q = PriceQuestion
    query = questions_with_state().order_by(q.closes_at, q.id).limit(limit).offset(offset)
    if company_id is not None:
        query = query.where(q.company_id == company_id)
    if upcoming:
        query = query.where(q.lock_before > func.now())
    return [show_question(question, state) for question, state in await session.execute(query)]


@router.get("/price-questions/{question_id}")
async def show_price_question(question_id: int, session: Session) -> PriceQuestionOut:
    query = questions_with_state().where(PriceQuestion.id == question_id)
    row = (await session.execute(query)).one_or_none()
    if row is None:
        raise HTTPException(404, "No price question with this id")
    return show_question(*row)


@router.post("/price-questions/{question_id}/runs", status_code=202)
async def start_price_run(
    question_id: int, body: RunIn, session: Session, settings: SettingsInUse, runner: CurrentRunner
) -> RunStarted:
    question = await find_question(session, question_id)
    ready = await check_request(session, body, settings, runner)
    now = await database_clock(session)
    if question.lock_before <= now:
        raise HTTPException(409, TOO_LATE)
    run = Run(
        event_id=question.id,
        prompt_version=PRICE_PROMPT_VERSION,
        currency=question.currency,
        started_at=now,
    )
    return await begin(session, run, body, ready, question.company_id, runner)


@router.get("/price-questions/{question_id}/runs")
async def list_price_runs(
    question_id: int, session: Session, limit: Limit = 100, offset: Offset = 0
) -> list[EventRunOut]:
    """Newest first."""
    await one_moment(session)
    await find_question(session, question_id)
    return await runs_about(session, question_id, limit, offset)


@router.get("/price-questions/{question_id}/estimate")
async def estimate_price_run(
    question_id: int,
    lineup_id: int,
    session: Session,
    settings: SettingsInUse,
    runner: CurrentRunner,
    desk: Annotated[Desk, Depends(get_desk)],
) -> RunCostOut:
    """With the stored documents that a run would read now. It stores and spends nothing."""
    question = await find_question(session, question_id)
    lineup = await session.get(Lineup, lineup_id, options=[selectinload(Lineup.agents)])
    if lineup is None:
        raise HTTPException(404, "No lineup with this id")
    now = await database_clock(session)
    papers = stored_papers(await choose_documents(session, question.company_id, now))
    agents = Counter((Role(agent.role), agent.model) for agent in lineup.agents)
    price = await estimate(agents, question, papers, desk.ask_prices, settings.run_budget_usd)
    obstacle = await _obstacle(
        session,
        question.lock_before <= now,
        {agent.model for agent in lineup.agents},
        price,
        runner.tools.providers,
    )
    return RunCostOut(
        estimate=show_estimate(price),
        reading=show_reading(papers),
        can_start=obstacle is None,
        reason=obstacle.text if obstacle else None,
        blocked_by=obstacle.word if obstacle else None,
    )


async def _obstacle(
    session: AsyncSession, late: bool, models: set[str], price: Estimate, providers: Providers
) -> Obstacle | None:
    if late:
        return Obstacle(BlockedBy.DEADLINE_PASSED, TOO_LATE)
    if missing := sorted({split_model(model)[0] for model in models} - providers.keys()):
        return Obstacle(BlockedBy.NO_KEY, f"No API key is set for: {', '.join(missing)}")
    if refusal := await foresee_refusal(session, models, price.budget_usd, providers):
        return refusal
    return Obstacle(BlockedBy.NO_PRICE, price.refused) if price.refused else None


@router.get("/price-questions/{question_id}/results")
async def list_price_results(question_id: int, session: Session) -> list[PriceResultOut]:
    """Newest first, with everything that was corrected later."""
    await find_question(session, question_id)
    results = await session.scalars(
        select(PriceResult).filter_by(question_id=question_id).order_by(PriceResult.number.desc())
    )
    return [PriceResultOut.model_validate(result) for result in results]


@router.post("/price-questions/{question_id}/recheck")
async def recheck_price_result(
    question_id: int, body: RecheckIn, request: Request, session: Session, _: KnownCloses
) -> RecheckOut:
    """Reads the stored close once more, for when the source has corrected it. No figure can be
    sent: if the source is wrong, it has to be corrected there."""
    question = await find_question(session, question_id)
    if question.closes_at > await database_clock(session):
        raise HTTPException(409, "The day of this question has not ended yet")
    await session.rollback()  # So that the list below is read after the recorder has written.
    recorder: Recorder = request.app.state.recorder
    outcome = await recorder.record(question_id, body.reason)
    results = await list_price_results(question_id, session)
    return RecheckOut(
        outcome=outcome,
        note=SPLITS_UNKNOWN if outcome is Recorded.SPLITS_UNKNOWN else None,
        result=results[0] if results else None,
    )


@router.get("/companies/{company_id}/market-questions")
async def list_market_questions(
    company_id: int, request: Request, session: Session
) -> MarketQuestionsOut:
    """The questions about closes of this company that are open on Polymarket now, to ask exactly
    one of them here. Without any price, and nothing of it is stored."""
    company = await find_company(session, company_id)
    if company.country != Country.US:
        return MarketQuestionsOut(note="Polymarket only asks about US shares.", questions=[])
    now = await database_clock(session)
    asked = await session.execute(
        select(PriceQuestion.day, PriceQuestion.level, PriceQuestion.id).where(
            PriceQuestion.company_id == company_id, PriceQuestion.closes_at > now
        )
    )
    ours: dict[tuple[date, Decimal], int] = {(day, level): id for day, level, id in asked}
    ticker = company.ticker
    await session.close()  # Gives the connection back while Polymarket works.
    market: Polymarket = request.app.state.polymarket
    try:
        found = await market.open_questions(ticker, now)
    except SourceError as problem:
        raise HTTPException(502, f"Polymarket cannot be read right now: {problem}") from None
    except ValueError:  # Its content stays out of the answer.
        raise HTTPException(502, "Polymarket sent an answer in an unknown form") from None

    shown = []
    for question in found:
        horizon = reason = None
        try:
            horizon = set_terms(EXCHANGES[Country.US], question.day, now).horizon
        except CannotAsk as problem:
            reason = str(problem)
        shown.append(
            MarketQuestionOut(
                day=question.day,
                level=question.level,
                horizon=horizon,
                traded=question.traded,
                can_ask=reason is None,
                reason=reason,
                question_id=ours.get((question.day, question.level)),
            )
        )
    note = HELD_BACK if shown else "Polymarket has no open question about closes of this share."
    return MarketQuestionsOut(note=note, questions=shown)
