from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import Select, String, case, exists, func, select, type_coerce
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from stockme.api.event_schemas import (
    EarlierReportOut,
    EventDetailOut,
    EventListed,
    EventState,
    EventWithState,
    ReportForecastOut,
    TimeDecisionOut,
)
from stockme.api.runs import database_clock
from stockme.api.schemas import CompanyIn, CompanyListed, CompanyOut, EventIn, EventOut, EventPatch
from stockme.db import REPORT_CANNOT_REOPEN, Session, error_code, one_moment
from stockme.lab.glance import glance_at_reports, has_fakes
from stockme.lab.records import LockedForecast
from stockme.models import (
    REPORT_QUESTIONS,
    Company,
    Country,
    EarningsEvent,
    Forecast,
    Question,
    Result,
    Run,
    RunStatus,
)
from stockme.questions.closes import Closes
from stockme.questions.ready import companies_ready
from stockme.sources.earlier_reports import find_earlier_report
from stockme.sources.finnhub_earnings import SAME_REPORT, in_use
from stockme.sources.models import EstimateSnapshot

router = APIRouter(tags=["companies"])

Limit = Annotated[int, Query(ge=1, le=500)]
Offset = Annotated[int, Query(ge=0)]


def events_with_state() -> Select[EarningsEvent, str, bool]:
    """Each event with where it stands and whether that is only a test, all in one query."""
    # Each question has one first result, whatever was corrected later.
    answered = (
        select(func.count())
        .where(Result.event_id == EarningsEvent.id, Result.number == 1)
        .scalar_subquery()
    )
    locked = select(Forecast.id).where(Forecast.event_id == EarningsEvent.id).exists()
    at_work = (
        select(Run.id)
        .where(Run.event_id == EarningsEvent.id, Run.status == RunStatus.RUNNING)
        .exists()
    )
    state = case(  # The first that fits.
        (answered == len(REPORT_QUESTIONS), EventState.RESULT_RECORDED),
        (answered > 0, EventState.RESULT_INCOMPLETE),
        (EarningsEvent.report_at <= func.now(), EventState.RESULT_MISSING),
        (locked, EventState.LOCKED),
        (at_work, EventState.RUNNING),
        else_=EventState.NO_FORECAST,
    )
    is_real = (
        select(Forecast.id)
        .join(Run, Run.id == Forecast.run_id)
        .where(Forecast.event_id == EarningsEvent.id, ~has_fakes(Run.lineup_id))
        .exists()
    )
    return select(EarningsEvent, type_coerce(state, String), locked & ~is_real).options(
        joinedload(EarningsEvent.company)
    )


def show_event(event: EarningsEvent, state: str, made_up: bool) -> EventWithState:
    return EventWithState(
        **dict(EventOut.model_validate(event)), state=EventState(state), made_up=made_up
    )


@router.post("/companies", status_code=201)
async def add_company(body: CompanyIn, session: Session) -> CompanyOut:
    company = Company(**body.model_dump())
    session.add(company)
    try:
        await session.commit()
    except IntegrityError as error:
        raise HTTPException(409, "This ticker or ISIN is already registered") from error
    return CompanyOut.model_validate(company)


@router.get("/companies")
async def list_companies(
    request: Request,
    session: Session,
    country: Country | None = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> list[CompanyListed]:
    now = await database_clock(session)
    query = select(Company).order_by(Company.name, Company.id).limit(limit).offset(offset)
    if country is not None:
        query = query.where(Company.country == country)
    companies = (await session.scalars(query)).all()
    closes: Closes | None = request.app.state.closes
    ready = await companies_ready(session, closes, companies, now)
    return [
        CompanyListed(**dict(CompanyOut.model_validate(company)), can_ask_share=company.id in ready)
        for company in companies
    ]


@router.post("/companies/{company_id}/events", status_code=201)
async def add_event(company_id: int, body: EventIn, session: Session) -> EventOut:
    company = await session.get(Company, company_id)
    if company is None:
        raise HTTPException(404, "No company with this id")
    other = await session.scalar(
        select(EarningsEvent)
        .where(
            EarningsEvent.company_id == company_id,
            EarningsEvent.period != body.period,
            EarningsEvent.report_at.between(
                body.report_at - SAME_REPORT, body.report_at + SAME_REPORT
            ),
        )
        .order_by(EarningsEvent.id)
        .limit(1)
    )
    if other is not None:
        raise HTTPException(
            409,
            f"This company already has an event for {other.period} within "
            f"{SAME_REPORT.days} days of this one, so both would mean the same report",
        )
    event = EarningsEvent(
        company=company,
        **body.model_dump(),
        eps_estimate_follows_source=body.eps_estimate is None,  # Not entered, so left to it.
    )
    session.add(event)
    try:
        await session.commit()
    except IntegrityError as error:
        raise HTTPException(409, "This company already has an event for this period") from error
    return EventOut.model_validate(event)


@router.get("/events")
async def list_events(
    session: Session, upcoming: bool = False, limit: Limit = 100, offset: Offset = 0
) -> list[EventListed]:
    query = (
        events_with_state()
        .order_by(EarningsEvent.report_at, EarningsEvent.id)
        .limit(limit)
        .offset(offset)
    )
    if upcoming:
        query = query.where(EarningsEvent.report_at > func.now())  # As for `state`.
    await one_moment(session)
    rows = (await session.execute(query)).all()
    shown = await glance_at_reports(session, [event.id for event, *_ in rows])
    return [
        EventListed(
            **dict(show_event(event, state, made_up)),
            forecast=_show_forecast(*shown[event.id]) if event.id in shown else None,
        )
        for event, state, made_up in rows
    ]


def _show_forecast(question: Question, forecast: LockedForecast) -> ReportForecastOut:
    return ReportForecastOut(
        question=question,
        median=Decimal(f"{forecast.median:.6f}"),  # As it is stored.
        made_up=forecast.made_up,
    )


@router.get("/events/{event_id}")
async def show_one_event(event_id: int, session: Session) -> EventDetailOut:
    await one_moment(session)
    return await read_event(session, event_id)


async def read_event(session: AsyncSession, event_id: int) -> EventDetailOut:
    query = events_with_state().where(EarningsEvent.id == event_id)
    row = (await session.execute(query)).one_or_none()
    if row is None:
        raise HTTPException(404, "No event with this id")
    event = row[0]
    earlier = await find_earlier_report(session, event)
    return EventDetailOut(
        **dict(show_event(*row)),
        earlier_report=EarlierReportOut.model_validate(earlier) if earlier else None,
        time_decision=await _time_decision(session, event),
    )


async def _time_decision(session: AsyncSession, event: EarningsEvent) -> TimeDecisionOut | None:
    decided_at = event.time_decided_at
    if decided_at is None:
        return None
    s = EstimateSnapshot
    recorded = exists().where(Result.event_id == event.id, Result.recorded_at <= decided_at)
    seen = exists().where(
        s.company_id == event.company_id,
        s.period == event.period,
        s.eps_actual.is_not(None),
        s.taken_at <= decided_at,
    )
    return TimeDecisionOut(
        refused_source_time=event.refused_source_time,
        decided_at=decided_at,
        result_was_known=(await session.scalars(select(recorded | seen))).one(),
    )


@router.patch("/events/{event_id}")
async def change_event(event_id: int, body: EventPatch, session: Session) -> EventDetailOut:
    """Send only what is to change. Data sources then leave that field alone. A value that is
    the same as before changes nothing."""
    event = await session.get(
        EarningsEvent,
        event_id,
        options=[joinedload(EarningsEvent.company)],
        with_for_update={"of": EarningsEvent},  # A data source may be changing it.
    )
    if event is None:
        raise HTTPException(404, "No event with this id")
    sent = body.model_dump(exclude_unset=True)
    decides = "refused_source_time" in sent
    refused = sent.pop("refused_source_time", None)
    was_open = await find_earlier_report(session, event) is not None
    changed = {field: value for field, value in sent.items() if value != getattr(event, field)}
    if changed.keys() & {"eps_basis", "currency"}:
        if await in_use(session, event):
            raise HTTPException(
                409, "This event has runs or results, so its basis and currency stay"
            )
        if "eps_estimate" in sent:
            changed["eps_estimate"] = sent["eps_estimate"]  # Now for the new basis.
        elif event.eps_estimate_follows_source:
            event.eps_estimate = None  # The source gave it for the basis from before.
    for field, value in changed.items():
        setattr(event, field, value)
        if field in ("report_at", "eps_estimate"):
            setattr(event, f"{field}_follows_source", False)
    try:
        await session.flush()
        if decides:
            await _refuse_source_time(session, event, refused)
        elif "report_at" in changed:
            await _note_correction(session, event, was_open=was_open)
        await session.commit()
    except DBAPIError as error:
        if error_code(error) != REPORT_CANNOT_REOPEN:
            raise
        raise HTTPException(
            409,
            "The report time has passed and this event has runs or results, "
            "so it cannot move into the future",
        ) from error
    return await read_event(session, event.id)


async def _refuse_source_time(
    session: AsyncSession, event: EarningsEvent, source_time: datetime | None
) -> None:
    """Only what the source names now, so that nothing else can be stored. None goes back."""
    if source_time is None:
        if event.refused_source_time is not None:
            event.refused_source_time = None
            event.time_decided_at = await database_clock(session)
        return
    earlier = await find_earlier_report(session, event)
    if earlier is None and source_time == event.refused_source_time:
        return
    if earlier is None or source_time != earlier.report_at:
        now = f"It now names {earlier.report_at.isoformat()}" if earlier else "It names none now"
        raise HTTPException(409, f"The source does not name this as an earlier report time. {now}")
    event.refused_source_time = source_time
    event.time_decided_at = await database_clock(session)


async def _note_correction(session: AsyncSession, event: EarningsEvent, *, was_open: bool) -> None:
    """A new report time can settle the question, or open it again."""
    if await find_earlier_report(session, event, refused_too=True) is None:
        if was_open or event.refused_source_time is not None:
            event.refused_source_time = None
            event.time_decided_at = await database_clock(session)
    elif event.refused_source_time is None and (event.time_decided_at or not was_open):
        event.time_decided_at = await database_clock(session)
