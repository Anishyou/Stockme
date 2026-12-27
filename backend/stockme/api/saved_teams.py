"""What requests and answers say about teams that were saved with an instruction."""

from collections.abc import Sequence

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.api.schemas import MadeFromOut
from stockme.forecasting.instructions import SavedTeam, load_team
from stockme.lab.made_from import MadeFrom
from stockme.models import Role


def show_made_from(made_from: MadeFrom | None) -> MadeFromOut | None:
    return None if made_from is None else MadeFromOut.model_validate(made_from)


async def check_saved(
    session: AsyncSession, lineup_id: int | None, agents: Sequence[tuple[Role, str]]
) -> SavedTeam | None:
    """A draft that names its number gets its instructions. So it has to be that team."""
    if lineup_id is None:
        return None
    team = await load_team(session, lineup_id)
    if team is None:
        raise HTTPException(404, "No team with this id")
    if list(team.agents) != list(agents):
        raise HTTPException(422, f"Team {lineup_id} has other agents than these")
    return team
