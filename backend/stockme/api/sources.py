from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from stockme.api.companies import Limit, Offset
from stockme.api.runs import refuse_other_websites
from stockme.api.source_schemas import AllowanceOut, CollectedOut, EstimateOut, SourceOut
from stockme.db import Session
from stockme.models import Company
from stockme.sources import Collector
from stockme.sources.models import EstimateSnapshot

router = APIRouter(tags=["sources"])


def get_collector(request: Request) -> Collector:
    collector: Collector = request.app.state.collector
    return collector


CurrentCollector = Annotated[Collector, Depends(get_collector)]


@router.get("/sources")
async def list_sources(request: Request, collector: CurrentCollector) -> list[SourceOut]:
    usable = {source.name: source for source in collector.sources}
    allowances = await collector.allowances()
    return [
        SourceOut(
            name=kind.name,
            usable=kind.name in usable,
            problem=None if kind.name in usable else f"Set {kind.needs} to use this source",
            daily=kind.daily and request.app.state.settings.collect_daily,
            countries=sorted(usable.get(kind.name, kind).countries),
            allowance=AllowanceOut.model_validate(allowance)
            if (allowance := allowances.get(kind.name))
            else None,
        )
        for kind in request.app.state.source_kinds
    ]


@router.post("/companies/{company_id}/collect", dependencies=[Depends(refuse_other_websites)])
async def collect(
    company_id: int, session: Session, collector: CurrentCollector
) -> list[CollectedOut]:
    """Answers when all sources are done, which can take minutes the first time."""
    company = await session.get(Company, company_id)
    if company is None:
        raise HTTPException(404, "No company with this id")
    await session.close()  # Gives the connection back while the sources work.
    outcomes = await collector.collect(company)
    if not outcomes:
        raise HTTPException(
            409, f"No usable source covers companies from {company.country}, see GET /api/sources"
        )
    return [CollectedOut.model_validate(outcome) for outcome in outcomes]


@router.get("/companies/{company_id}/estimates")
async def list_estimates(
    company_id: int, session: Session, limit: Limit = 100, offset: Offset = 0
) -> list[EstimateOut]:
    """What the earnings calendar said day by day, newest first."""
    if await session.get(Company, company_id) is None:
        raise HTTPException(404, "No company with this id")
    snapshots = await session.scalars(
        select(EstimateSnapshot)
        .where(EstimateSnapshot.company_id == company_id)
        .order_by(EstimateSnapshot.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [EstimateOut.model_validate(snapshot) for snapshot in snapshots]
