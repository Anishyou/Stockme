"""Will the share close above a level on a day? See docs/specs/022-price-questions.md."""

from collections import Counter
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import Row, Select, String, case, func, select, type_coerce
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from stockme.api.chat import DocumentSizeIn, show_counting, show_estimate, show_reading
from stockme.api.companies import Limit, Offset
from stockme.api.event_schemas import EventRunOut
from stockme.api.events import runs_about
from stockme.api.price_schemas import (
    AskRefusedOut,
    BadInputOut,
    ListedForecastOut,
    ListedResultOut,
    MarketQuestionOut,
    MarketQuestionsOut,
    PriceQuestionIn,
    PriceQuestionOut,
    PriceResultOut,
    PriceState,
    PriceTermsOut,
    PriceWish,
    RecheckIn,
    RecheckOut,
    RunCostIn,
    RunCostOfNewIn,
    RunCostOut,
)
from stockme.api.runs import (
    CurrentDesk,
    CurrentRunner,
    SettingsInUse,
    begin,
    check_request,
    database_clock,
    locked_during_trading,
)
from stockme.api.same_reading import sizes_of
from stockme.api.saved_teams import check_saved
from stockme.api.schemas import AskedCloseOut, CompanyOut, RunIn, RunOut
from stockme.chat.desk import Desk
from stockme.chat.estimate import (
    DocumentSize,
    Estimate,
    Papers,
    estimate,
    named_papers,
    stored_papers,
)
from stockme.config import Settings
from stockme.db import TOO_LATE_TO_ASK, UNIQUE_VIOLATION, Session, error_code, one_moment
from stockme.forecasting.instructions import SavedTeam
from stockme.forecasting.monthly import foresee_refusal, only_free
from stockme.forecasting.obstacles import BlockedBy, Obstacle
from stockme.forecasting.price_prompts import PRICE_PROMPT_VERSION
from stockme.forecasting.repeats import find_lineup, foresee_counting
from stockme.forecasting.runner import Runner
from stockme.lab.glance import ShownForecast, ShownResult, glance_at
from stockme.markets import Polymarket
from stockme.models import (
    Company,
    Country,
    Forecast,
    PriceQuestion,
    PriceResult,
    Role,
    Run,
    RunStatus,
)
from stockme.providers import Providers, split_model
from stockme.questions.asking import Wish, refuse_the_same, work_out
from stockme.questions.calendar import EXCHANGES
from stockme.questions.closes import Closes
from stockme.questions.recorder import Recorded, Recorder
from stockme.questions.terms import CannotAsk, Refusal, set_terms
from stockme.sources.client import SourceError
from stockme.sources.documents import choose_documents
from stockme.sources.own_reports import NOT_READ_BY_THEM
from stockme.sources.price_history import price_history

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
HELD_BACK = (
    "Prices are held back until a forecast is locked, so that nobody chooses or judges a "
    "question by them."
)


def get_closes(request: Request) -> Closes:
    closes: Closes | None = request.app.state.closes
    if closes is None:
        raise CannotAsk(Refusal.NO_SOURCE, NO_PRICES)
    return closes


KnownCloses = Annotated[Closes, Depends(get_closes)]


async def find_company(session: AsyncSession, company_id: int) -> Company:
    company = await session.get(Company, company_id)
    if company is None:
        raise CannotAsk(Refusal.NO_COMPANY, "No company with this id")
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


async def show_questions(
    session: AsyncSession, rows: Sequence[Row[PriceQuestion, str]]
) -> list[PriceQuestionOut]:
    glances = await glance_at(session, [question.id for question, _ in rows])
    return [
        PriceQuestionOut(
            **dict(AskedCloseOut.model_validate(question)),
            company=CompanyOut.model_validate(question.company),
            state=PriceState(state),
            forecast=_show_forecast(question, glances[question.id].forecast),
            result=_show_result(glances[question.id].result),
        )
        for question, state in rows
    ]


def _show_forecast(
    question: PriceQuestion, shown: ShownForecast | None
) -> ListedForecastOut | None:
    if shown is None:
        return None
    forecast = shown.forecast
    return ListedForecastOut(
        run_id=forecast.run_id,
        version=forecast.version,
        median=Decimal(f"{forecast.median:.6f}"),  # As it is stored.
        locked_at=forecast.locked_at,
        locked_during_trading=locked_during_trading(question, forecast.locked_at),
        made_up=shown.made_up,
        versions=shown.versions,
        one_model=forecast.one_model,
        call=shown.call,
    )


def _show_result(shown: ShownResult | None) -> ListedResultOut | None:
    if shown is None:
        return None
    result = shown.result
    return ListedResultOut(
        close=result.close, shares=result.shares, currency=result.currency, answer=shown.answer
    )


# How the refusals of questions/ are sent. The sentence stands in `detail`, as everywhere.
STATUS = {
    Refusal.NO_COMPANY: 404,
    Refusal.OUTSIDE_CALENDAR: 422,
    Refusal.NO_TRADING_DAY: 422,
    Refusal.TOO_NEAR: 422,
    Refusal.TOO_FAR: 422,
    Refusal.LEVEL_TOO_FAR: 422,
}
REFUSED: dict[int | str, dict[str, Any]] = {
    404: {"model": AskRefusedOut},
    409: {"model": AskRefusedOut},
    422: {"model": AskRefusedOut | BadInputOut},
}


async def refuse_to_ask(_: Request, error: Exception) -> Response:
    """All others are conflicts with what is stored so far."""
    assert isinstance(error, CannotAsk)  # noqa: S101  (registered for this type)
    last = error.last_close
    refused = AskRefusedOut(
        detail=str(error),
        code=error.refusal,
        question_id=error.question_id,
        last_close=last.close if last else None,
        last_close_day=last.day if last else None,
        currency=last.currency if last else None,
    )
    return JSONResponse(refused.model_dump(mode="json"), STATUS.get(error.refusal, 409))


@router.get("/companies/{company_id}/price-questions/preview", responses=REFUSED)
async def preview_price_question(
    company_id: int,
    wish: Annotated[PriceWish, Query()],
    session: Session,
    closes: KnownCloses,
) -> PriceTermsOut:
    """What the question would say if it were asked now. Nothing is stored. It is refused where
    the asking would be, in the same words."""
    question = await _work_out(session, closes, company_id, wish)
    return PriceTermsOut.model_validate(question)


@router.post("/companies/{company_id}/price-questions", status_code=201, responses=REFUSED)
async def add_price_question(
    company_id: int, body: PriceQuestionIn, session: Session, closes: KnownCloses
) -> PriceQuestionOut:
    """It never changes afterwards. The same company, day and level exist once."""
    question = await _work_out(session, closes, company_id, body)
    if body.seen and dict(body.seen) != dict(PriceTermsOut.model_validate(question)):
        raise CannotAsk(
            Refusal.TERMS_CHANGED,
            "The question is no longer the one of the preview, because a new close has come in or "
            "time has passed. Nothing was stored. Look at it once more",
        )
    session.add(question)
    try:
        await session.commit()
    except DBAPIError as error:
        await session.rollback()
        if error_code(error) == TOO_LATE_TO_ASK:
            raise CannotAsk(Refusal.DEADLINE_PASSED, TOO_LATE) from error
        if error_code(error) == UNIQUE_VIOLATION:  # Somebody asked it at the same moment.
            await refuse_the_same(session, question)
        raise
    return await _show_one(session, question.id)


async def _work_out(
    session: AsyncSession, closes: Closes, company_id: int, wish: PriceWish
) -> PriceQuestion:
    """The one way to both the preview and the question itself."""
    company = await find_company(session, company_id)
    now = await database_clock(session)
    wanted = Wish(wish.horizon, wish.day, wish.level)
    return await work_out(session, closes, company, wanted, now)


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
    await one_moment(session)
    return await show_questions(session, (await session.execute(query)).all())


@router.get("/price-questions/{question_id}")
async def show_price_question(question_id: int, session: Session) -> PriceQuestionOut:
    await one_moment(session)
    return await _show_one(session, question_id)


async def _show_one(session: AsyncSession, question_id: int) -> PriceQuestionOut:
    query = questions_with_state().where(PriceQuestion.id == question_id)
    rows = (await session.execute(query)).all()
    if not rows:
        raise HTTPException(404, "No price question with this id")
    [shown] = await show_questions(session, rows)
    return shown


@router.post("/price-questions/{question_id}/runs", status_code=202)
async def start_price_run(
    question_id: int,
    body: RunIn,
    session: Session,
    settings: SettingsInUse,
    runner: CurrentRunner,
    desk: CurrentDesk,
) -> RunOut:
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
    return await begin(session, run, body, ready, question, runner, desk.ask_prices)


@router.get("/price-questions/{question_id}/runs")
async def list_price_runs(
    question_id: int, session: Session, limit: Limit = 100, offset: Offset = 0
) -> list[EventRunOut]:
    """Newest first."""
    await one_moment(session)
    await find_question(session, question_id)
    return await runs_about(session, question_id, limit, offset)


@router.post("/price-questions/{question_id}/estimate")
async def estimate_price_run(
    question_id: int,
    body: RunCostIn,
    session: Session,
    settings: SettingsInUse,
    runner: CurrentRunner,
    desk: CurrentDesk,
) -> RunCostOut:
    """With what the run would read. It stores and spends nothing."""
    question = await find_question(session, question_id)
    agents = [(agent.role, agent.model) for agent in body.agents]
    if body.documents_of_run is not None:
        papers = named_papers(
            await sizes_of(session, body.documents_of_run, question.id),
            nothing_to_compare=NOT_READ_BY_THEM,
        )
    else:
        papers = await _papers_of(session, body.documents, question.company_id)
    team = await check_saved(session, body.lineup_id, agents)
    return await _work_out_cost(session, question, agents, settings, runner, desk, papers, team)


@router.post("/companies/{company_id}/price-questions/estimate", responses=REFUSED)
async def estimate_new_price_run(
    company_id: int,
    body: RunCostOfNewIn,
    session: Session,
    closes: KnownCloses,
    settings: SettingsInUse,
    runner: CurrentRunner,
    desk: CurrentDesk,
) -> RunCostOut:
    """The same for a question that nobody has asked yet, so that its cost and all that is in the
    way are known before it is stored for good. It stores and spends nothing. It is refused where
    the preview is."""
    question = await _work_out(session, closes, company_id, body)
    question.company = await find_company(session, company_id)
    papers = await _papers_of(session, body.documents, company_id)
    agents = [(agent.role, agent.model) for agent in body.agents]
    team = await check_saved(session, body.lineup_id, agents)
    return await _work_out_cost(session, question, agents, settings, runner, desk, papers, team)


async def _papers_of(
    session: AsyncSession, own: Sequence[DocumentSizeIn], company_id: int
) -> Papers:
    """What a run would read: its own documents with the past share prices, or what is stored."""
    now = await database_clock(session)
    if not own:
        return stored_papers(await choose_documents(session, company_id, now))
    sizes = [DocumentSize(size.text_bytes, size.title_bytes) for size in own]
    return named_papers(sizes, await price_history(session, company_id, now))


async def _work_out_cost(
    session: AsyncSession,
    question: PriceQuestion,
    agents: Sequence[tuple[Role, str]],
    settings: Settings,
    runner: Runner,
    desk: Desk,
    papers: Papers,
    team: SavedTeam | None,
) -> RunCostOut:
    models = {model for _, model in agents}
    providers = runner.tools.providers
    now = await database_clock(session)
    price = await estimate(
        Counter(agents),
        question,
        papers,
        desk.ask_prices,
        settings.run_budget_usd,
        instructions=team.instructions if team else (),
    )
    late = question.lock_before <= now
    obstacle = await _obstacle(session, late, models, price, providers)
    counting = None
    if not late:
        counting = await foresee_counting(
            session,
            question,
            team.id if team else await find_lineup(session, agents),
            free=only_free(models, providers),
            usual_usd=price.usual_usd,
        )
    return RunCostOut(
        estimate=show_estimate(price),
        reading=show_reading(papers, {role for role, _ in agents}),
        can_start=obstacle is None,
        reason=obstacle.text if obstacle else None,
        blocked_by=obstacle.word if obstacle else None,
        counting=show_counting(counting),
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
    if price.refused:
        return Obstacle(BlockedBy.NO_PRICE, price.refused)
    return Obstacle(BlockedBy.OVER_RUN_BUDGET, price.too_dear) if price.too_dear else None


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
        horizon = reason = code = None
        try:
            horizon = set_terms(EXCHANGES[Country.US], question.day, now).horizon
        except CannotAsk as problem:
            reason, code = str(problem), problem.refusal
        shown.append(
            MarketQuestionOut(
                day=question.day,
                level=question.level,
                horizon=horizon,
                traded=question.traded,
                can_ask=reason is None,
                reason=reason,
                code=code,
                question_id=ours.get((question.day, question.level)),
            )
        )
    note = HELD_BACK if shown else "Polymarket has no open question about closes of this share."
    return MarketQuestionsOut(note=note, questions=shown)
