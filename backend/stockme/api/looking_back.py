from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.api.look_back_schemas import (
    CausesOut,
    CommonCauseOut,
    DecisionIn,
    ForecastLookBacksOut,
    IdeaOfCallOut,
    IdeaOut,
    InCommonOut,
    LookBackCostOut,
    LookBackIn,
    LookBackOut,
    LookBackRefusalOut,
    PointOut,
    ShortageOut,
    SwitchIn,
    SwitchOut,
    WrongCallOut,
)
from stockme.api.schemas import Model
from stockme.db import Session, one_moment
from stockme.forecasting.instructions import clean_line
from stockme.forecasting.monthly import foresee_refusal
from stockme.forecasting.obstacles import Obstacle
from stockme.lab.counting import Scored
from stockme.looking_back import switch
from stockme.looking_back.by_itself import ByItself
from stockme.looking_back.candidates import Candidate, find_candidates
from stockme.looking_back.causes import say
from stockme.looking_back.common import ENOUGH, InCommon, WrongCall, find_in_common, load_decisions
from stockme.looking_back.desk import NOT_SCORED, WHAT, CannotLookBack, Cost, LookBackDesk, in_cents
from stockme.looking_back.shown import choose_shown, is_about, is_made_up, load_look_backs
from stockme.models import (
    Cause,
    Company,
    DecidedIdea,
    EarningsEvent,
    IdeaDecision,
    Lineup,
    LookBack,
    LookBackCall,
    LookBackSwitch,
    PriceQuestion,
    Subject,
)

router = APIRouter(prefix="/looking-back", tags=["looking back"])


def get_desk(request: Request) -> LookBackDesk:
    desk: LookBackDesk = request.app.state.look_backs
    return desk


def get_loop(request: Request) -> ByItself:
    loop: ByItself = request.app.state.look_backs_by_itself
    return loop


Desk = Annotated[LookBackDesk, Depends(get_desk)]
Loop = Annotated[ByItself, Depends(get_loop)]
ChosenModel = Annotated[Model, Query(description="The one that would look back")]


@router.get("/subjects/{subject_id}")
async def show_look_backs(subject_id: int, session: Session) -> list[ForecastLookBacksOut]:
    """For each forecast about a report or a price question, in the order in which they were
    locked."""
    await one_moment(session)
    if await session.get(Subject, subject_id) is None:
        raise HTTPException(404, "No report or price question with this id")
    candidates = (await find_candidates(session, [subject_id]))[subject_id]
    look_backs = await load_look_backs(session, [one.forecast.id for one in candidates])
    costs = await _load_costs(session, look_backs)
    decisions = await load_decisions(session)
    return [
        _show_forecast(one, look_backs.get(one.forecast.id, []), costs, decisions)
        for one in candidates
    ]


@router.get("/forecasts/{forecast_id}/cost")
async def estimate_look_back(
    forecast_id: int, model: ChosenModel, session: Session, desk: Desk
) -> LookBackCostOut:
    """What it would cost to look back on this forecast now, or why that is not possible."""
    try:
        cost = (await desk.prepare(forecast_id, model)).cost
    except CannotLookBack as refusal:
        return LookBackCostOut(usual_usd=None, at_most_usd=None, refusal=_show_refusal(refusal))
    obstacle = await foresee_refusal(session, {model}, cost.at_most_usd, desk.tools.providers, WHAT)
    return _show_cost(cost, obstacle)


@router.post("/forecasts/{forecast_id}", status_code=202)
async def look_back(
    forecast_id: int, body: LookBackIn, session: Session, desk: Desk
) -> LookBackOut:
    """Starts in the background. Asking again adds another one, and the earlier ones stay."""
    try:
        prepared = await desk.prepare(forecast_id, body.model)
        number = await desk.start(prepared, seen_usd=body.at_most_usd)
    except CannotLookBack as refusal:
        raise HTTPException(409, str(refusal)) from None
    started = await session.get_one(LookBack, number)
    # It was about the newest result a moment ago.
    return _show(started, {}, {}, about_earlier_result=False)


@router.get("/switch")
async def show_switch(session: Session, loop: Loop) -> SwitchOut:
    state = await switch.read(session)
    return SwitchOut(
        is_on=state.is_on,
        model=state.model,
        since=state.since,
        at_most_usd=state.at_most_usd,
        problem=_show_refusal(loop.problem) if state.is_on and loop.problem else None,
    )


@router.get("/switch/cost")
async def estimate_by_itself(model: ChosenModel, session: Session, desk: Desk) -> LookBackCostOut:
    """What each one roughly costs with this model, before there is anything to read. Whoever
    switches it on agrees to `at_most_usd`. Whether that fits into the month is only looked at once
    there is something to do, so the only refusals here are those that keep the switch from going
    on."""
    try:
        cost = await desk.foresee(model)
    except CannotLookBack as refusal:
        return LookBackCostOut(usual_usd=None, at_most_usd=None, refusal=_show_refusal(refusal))
    return _show_cost(cost, await _find_no_budget(session, desk, model))


@router.put("/switch")
async def set_switch(body: SwitchIn, session: Session, desk: Desk, loop: Loop) -> SwitchOut:
    """On covers the results recorded from this moment on. A look back that is running goes on.
    It is refused if one can cost more by now than the owner has seen."""
    agreed = in_cents(body.at_most_usd or Decimal(0)) if body.is_on else None
    if agreed is not None:
        try:
            # Also refuses a model that can never be used.
            most = in_cents((await desk.foresee(body.model)).at_most_usd)
        except CannotLookBack as refusal:
            raise HTTPException(409, str(refusal)) from None
        if obstacle := await _find_no_budget(session, desk, body.model):
            raise HTTPException(409, obstacle.text)
        if most > agreed:
            raise HTTPException(
                409,
                f"Nothing has changed, because the price has risen: each one can now cost up to "
                f"${most:,}, and not ${agreed:,}. Press again if you agree",
            )
    session.add(LookBackSwitch(is_on=body.is_on, model=body.model, at_most_usd=agreed))
    await session.commit()
    loop.problem = None
    return await show_switch(session, loop)


@router.get("/in-common")
async def show_in_common(session: Session) -> InCommonOut:
    await one_moment(session)
    real, made_up = await find_in_common(session)
    calls = [
        one
        for found in (real, made_up)
        for own in (*found.causes.values(), found.kept)
        for one in own
    ]
    subjects = await _load_subjects(session, {one.candidate.forecast.event_id for one in calls})
    versions = await _load_versions(session)
    return InCommonOut(
        enough=ENOUGH,
        real=_show_causes(real, subjects, versions),
        made_up=_show_causes(made_up, subjects, versions),
    )


@router.put("/ideas/{look_back_id}")
async def decide_about_idea(look_back_id: int, body: DecisionIn, session: Session) -> IdeaOut:
    """Only sorts the list. Earlier decisions are kept."""
    found = await session.get(LookBack, look_back_id)
    if found is None or found.idea_change is None:
        raise HTTPException(404, "No idea with this number")
    session.add(DecidedIdea(look_back_id=look_back_id, decision=body.decision))
    await session.commit()
    idea = _show_idea(found, body.decision)
    assert idea is not None  # noqa: S101  (looked at above, and it can never change)
    return idea


async def _find_no_budget(session: AsyncSession, desk: LookBackDesk, model: str) -> Obstacle | None:
    """For the switch: nothing has to fit yet, but there has to be a budget."""
    return await foresee_refusal(session, {model}, Decimal(0), desk.tools.providers, WHAT)


def _show_cost(cost: Cost, obstacle: Obstacle | None) -> LookBackCostOut:
    return LookBackCostOut(
        usual_usd=cost.usual_usd,
        at_most_usd=cost.at_most_usd,
        refusal=_show_refusal(CannotLookBack.because_of(obstacle)) if obstacle else None,
    )


def _show_refusal(refusal: CannotLookBack) -> LookBackRefusalOut:
    shortage = refusal.shortage
    return LookBackRefusalOut(
        text=str(refusal),
        code=refusal.word,
        shortage=ShortageOut.model_validate(shortage) if shortage else None,
        agree_usd=refusal.agree_usd,
    )


type Versions = Mapping[int, Sequence[int]]
type Costs = Mapping[int, tuple[Decimal, bool]]


async def _load_costs(session: AsyncSession, look_backs: Mapping[int, Sequence[LookBack]]) -> Costs:
    """What the calls of each have cost so far, and whether all of that is known."""
    numbers = [one.id for own in look_backs.values() for one in own]
    booked = func.coalesce(LookBackCall.cost_usd, LookBackCall.reserved_usd)
    rows = await session.execute(
        select(
            LookBackCall.look_back_id,
            func.sum(booked),
            func.bool_and(func.coalesce(LookBackCall.cost_known, False)),
        )
        .where(LookBackCall.look_back_id.in_(numbers))
        .group_by(LookBackCall.look_back_id)
    )
    return {number: (cost, known) for number, cost, known in rows}


def _show_forecast(
    candidate: Candidate,
    look_backs: Sequence[LookBack],
    costs: Costs,
    decisions: Mapping[int, IdeaDecision],
) -> ForecastLookBacksOut:
    shown = choose_shown(look_backs, candidate.result)
    judged, result = candidate.judged, candidate.result

    def show(one: LookBack) -> LookBackOut:
        return _show(one, costs, decisions, about_earlier_result=not is_about(one, result))

    return ForecastLookBacksOut(
        forecast_id=candidate.forecast.id,
        run_id=candidate.forecast.run_id,
        question=candidate.question,
        made_up=candidate.forecast.made_up,
        call=judged.call if isinstance(judged, Scored) else None,
        cannot=None if isinstance(judged, Scored) else NOT_SCORED[judged],
        running=show(shown.running) if shown.running else None,
        newest=show(shown.newest) if shown.newest else None,
        failed=show(shown.failed) if shown.failed else None,
        earlier=[show(one) for one in shown.earlier],
    )


def _show(
    look_back: LookBack,
    costs: Costs,
    decisions: Mapping[int, IdeaDecision],
    *,
    about_earlier_result: bool,
) -> LookBackOut:
    cost, known = costs.get(look_back.id, (Decimal(0), True))
    fields: dict[str, Any] = {
        name: getattr(look_back, name)
        for name in LookBackOut.model_fields
        if name in LookBack.__table__.columns and name != "points"
    }
    return LookBackOut(
        **fields,
        made_up=is_made_up(look_back),
        about_earlier_result=about_earlier_result,
        cause_text=say(Cause(look_back.cause)) if look_back.cause else None,
        points=[PointOut.model_validate(point) for point in look_back.points or []],
        idea=_show_idea(look_back, decisions.get(look_back.id, IdeaDecision.UNDECIDED)),
        cost_usd=cost,
        cost_known=known,
    )


def _show_idea(look_back: LookBack, decision: IdeaDecision) -> IdeaOut | None:
    if look_back.idea_change is None:
        return None
    return IdeaOut(
        change=clean_line(look_back.idea_change),  # Older ones were stored as they came.
        agent=look_back.idea_agent or "",
        effect=clean_line(look_back.idea_effect or ""),
        decision=decision,
    )


async def _load_subjects(
    session: AsyncSession, subjects: Collection[int]
) -> Mapping[int, tuple[Company, str]]:
    """The company of each, and the period or day."""
    events = await session.execute(
        select(EarningsEvent.id, Company, EarningsEvent.period)
        .join(Company, Company.id == EarningsEvent.company_id)
        .where(EarningsEvent.id.in_(subjects))
    )
    questions = await session.execute(
        select(PriceQuestion.id, Company, PriceQuestion.day)
        .join(Company, Company.id == PriceQuestion.company_id)
        .where(PriceQuestion.id.in_(subjects))
    )
    return {
        **{number: (company, period) for number, company, period in events},
        **{number: (company, day.isoformat()) for number, company, day in questions},
    }


async def _load_versions(session: AsyncSession) -> Versions:
    """The teams that were made from the idea of each look back."""
    rows = await session.execute(
        select(Lineup.look_back_id, Lineup.id)
        .where(Lineup.look_back_id.is_not(None))
        .order_by(Lineup.id)
    )
    versions: defaultdict[int, list[int]] = defaultdict(list)
    for look_back_id, lineup_id in rows:
        versions[look_back_id or 0].append(lineup_id)
    return versions


def _show_causes(
    found: InCommon, subjects: Mapping[int, tuple[Company, str]], versions: Versions
) -> CausesOut:
    def show(one: WrongCall) -> WrongCallOut:
        own = versions.get(one.look_back.id, [])
        return _show_call(one, *subjects[one.candidate.forecast.event_id], own)

    return CausesOut(
        wrong_calls=found.calls,
        is_enough=found.is_enough,
        causes=[
            CommonCauseOut(
                cause=cause,
                text=say(cause),
                calls=[show(one) for one in own],
            )
            for cause, own in found.causes.items()
        ],
        kept=[show(one) for one in found.kept],
    )


def _show_call(
    one: WrongCall, company: Company, about: str, versions: Sequence[int]
) -> WrongCallOut:
    forecast = one.candidate.forecast
    idea = _show_idea(one.look_back, one.decision)
    return WrongCallOut(
        subject_id=forecast.event_id,
        run_id=forecast.run_id,
        version=forecast.version,
        question=one.candidate.question,
        company=company.name,
        ticker=company.ticker,
        about=about,
        chance=Decimal(f"{forecast.median:.6f}"),
        idea=(
            IdeaOfCallOut(**dict(idea), look_back_id=one.look_back.id, versions=list(versions))
            if idea
            else None
        ),
    )
