from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from stockme.api.companies import Limit, Offset
from stockme.api.schemas import LineupIn, LineupOut
from stockme.db import Session
from stockme.models import Lineup, LineupAgent
from stockme.providers import PROVIDERS

router = APIRouter(tags=["lineups"])


@router.get("/providers")
async def list_providers() -> list[str]:
    """What can stand before the colon of a model. A lineup with any other one is refused."""
    return [provider.name for provider in PROVIDERS]


@router.post("/lineups", status_code=201)
async def add_lineup(body: LineupIn, session: Session) -> LineupOut:
    """Lineups never change. To edit one, save the new version as another lineup."""
    lineup = Lineup(
        name=body.name,
        agents=[
            LineupAgent(position=position, role=agent.role, model=agent.model)
            for position, agent in enumerate(body.agents, start=1)
        ],
    )
    session.add(lineup)
    await session.commit()
    return LineupOut.model_validate(lineup)


@router.get("/lineups")
async def list_lineups(session: Session, limit: Limit = 100, offset: Offset = 0) -> list[LineupOut]:
    query = (
        select(Lineup)
        .options(selectinload(Lineup.agents))
        .order_by(Lineup.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [LineupOut.model_validate(lineup) for lineup in await session.scalars(query)]
