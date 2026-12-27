from fastapi import APIRouter, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from stockme.api.companies import Limit, Offset
from stockme.api.schemas import ClaudeTeamOut, LineupIn, LineupOut
from stockme.chat.lineup import CLAUDE_TEAM
from stockme.db import Session
from stockme.forecasting.repeats import find_lineup
from stockme.models import Lineup, LineupAgent
from stockme.providers import PROVIDERS, Anthropic

router = APIRouter(tags=["lineups"])

# Taken to save a lineup, so that two at once do not both find it missing. Any number will do,
# as long as nothing else locks the same one.
SAVING_A_LINEUP = 10_032


@router.get("/providers")
async def list_providers() -> list[str]:
    """What can stand before the colon of a model. A lineup with any other one is refused."""
    return [provider.name for provider in PROVIDERS]


@router.get("/claude-team")
async def show_claude_team(request: Request) -> ClaudeTeamOut:
    """What a team on Claude alone usually looks like. It only names models: nothing is asked of
    them, stored or spent."""
    connected = Anthropic.name in request.app.state.runner.tools.providers
    return ClaudeTeamOut(connected=connected, models=CLAUDE_TEAM)


@router.post(
    "/lineups",
    status_code=201,
    responses={200: {"model": LineupOut, "description": "These agents were saved before"}},
)
async def add_lineup(body: LineupIn, session: Session, response: Response) -> LineupOut:
    """Lineups never change. To edit one, save the new version as another lineup. If there is one
    with exactly these agents in this order, it is the answer, with the name that it has: the Lab
    tells versions apart by their lineup."""
    await session.execute(select(func.pg_advisory_xact_lock(SAVING_A_LINEUP)))
    if known := await find_lineup(session, [(agent.role, agent.model) for agent in body.agents]):
        response.status_code = 200
        there = await session.get_one(Lineup, known, options=[selectinload(Lineup.agents)])
        return LineupOut.model_validate(there)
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
