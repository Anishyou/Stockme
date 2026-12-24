from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import joinedload

from stockme.api.schemas import CompanyIn, CompanyOut, EventIn, EventOut, EventPatch
from stockme.db import REPORT_CANNOT_REOPEN, Session, error_code
from stockme.models import Company, Country, EarningsEvent

router = APIRouter(tags=["companies"])

Limit = Annotated[int, Query(ge=1, le=500)]
Offset = Annotated[int, Query(ge=0)]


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
    session: Session, country: Country | None = None, limit: Limit = 100, offset: Offset = 0
) -> list[CompanyOut]:
    query = select(Company).order_by(Company.name, Company.id).limit(limit).offset(offset)
    if country is not None:
        query = query.where(Company.country == country)
    return [CompanyOut.model_validate(c) for c in await session.scalars(query)]


@router.post("/companies/{company_id}/events", status_code=201)
async def add_event(company_id: int, body: EventIn, session: Session) -> EventOut:
    company = await session.get(Company, company_id)
    if company is None:
        raise HTTPException(404, "No company with this id")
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
) -> list[EventOut]:
    query = (
        select(EarningsEvent)
        .options(joinedload(EarningsEvent.company))
        .order_by(EarningsEvent.report_at, EarningsEvent.id)
        .limit(limit)
        .offset(offset)
    )
    if upcoming:
        query = query.where(EarningsEvent.report_at > datetime.now(UTC))
    return [EventOut.model_validate(e) for e in await session.scalars(query)]


@router.patch("/events/{event_id}")
async def change_event(event_id: int, body: EventPatch, session: Session) -> EventOut:
    event = await session.get(
        EarningsEvent,
        event_id,
        options=[joinedload(EarningsEvent.company)],
        with_for_update={"of": EarningsEvent},  # A data source may be changing it.
    )
    if event is None:
        raise HTTPException(404, "No event with this id")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(event, field, value)
        setattr(event, f"{field}_follows_source", False)  # Data sources now leave it alone.
    try:
        await session.commit()
    except DBAPIError as error:
        if error_code(error) != REPORT_CANNOT_REOPEN:
            raise
        raise HTTPException(
            409,
            "The report time has passed and this event has runs or results, "
            "so it cannot move into the future",
        ) from error
    return EventOut.model_validate(event)
