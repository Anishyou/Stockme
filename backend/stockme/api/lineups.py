from fastapi import APIRouter, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from stockme.api.companies import Limit, Offset
from stockme.api.saved_teams import show_made_from
from stockme.api.schemas import ClaudeTeamOut, LineupAgentOut, LineupIn, LineupOut
from stockme.chat.lineup import CLAUDE_TEAM
from stockme.db import Session
from stockme.forecasting.repeats import find_lineup
from stockme.lab.made_from import MadeFrom, load_made_from
from stockme.lab.trials import load_dropped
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


@router.get("/providers/connected")
async def list_connected_providers(request: Request) -> list[str]:
    """Those whose models can be asked: the key is there, or none is needed. Whether a key works,
    only a call can tell."""
    return sorted(request.app.state.runner.tools.providers)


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
    tells versions apart by their lineup. None that is saved or found here has an instruction."""
    await session.execute(select(func.pg_advisory_xact_lock(SAVING_A_LINEUP)))
    if known := await find_lineup(session, [(agent.role, agent.model) for agent in body.agents]):
        response.status_code = 200
        there = await session.get_one(Lineup, known, options=[selectinload(Lineup.agents)])
        return show_lineup(there)
    lineup = Lineup(
        name=body.name,
        agents=[
            LineupAgent(position=position, role=agent.role, model=agent.model)
            for position, agent in enumerate(body.agents, start=1)
        ],
    )
    session.add(lineup)
    await session.commit()
    return show_lineup(lineup)


@router.get("/lineups")
async def list_lineups(session: Session, limit: Limit = 100, offset: Offset = 0) -> list[LineupOut]:
    query = (
        select(Lineup)
        .options(selectinload(Lineup.agents))
        .order_by(Lineup.id.desc())
        .limit(limit)
        .offset(offset)
    )
    lineups = (await session.scalars(query)).all()
    made_from = await load_made_from(session, [lineup.id for lineup in lineups])
    dropped = await load_dropped(session)
    return [
        show_lineup(lineup, made_from.get(lineup.id), dropped=lineup.id in dropped)
        for lineup in lineups
    ]


def show_lineup(
    lineup: Lineup, made_from: MadeFrom | None = None, *, dropped: bool = False
) -> LineupOut:
    return LineupOut(
        id=lineup.id,
        name=lineup.name,
        created_at=lineup.created_at,
        agents=[LineupAgentOut.model_validate(agent) for agent in lineup.agents],
        made_from=show_made_from(made_from),
        dropped=dropped,
    )
