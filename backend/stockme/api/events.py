from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from stockme.api.companies import Limit, Offset
from stockme.api.event_schemas import EventRunOut, ResultIn, ResultOut
from stockme.db import (
    ESTIMATE_NOT_A_NUMBER,
    NOTHING_TO_CORRECT,
    REPORT_NOT_OUT_YET,
    RESULT_EXISTS,
    Session,
    error_code,
)
from stockme.models import AgentCall, EarningsEvent, Lineup, Question, Result, Run

router = APIRouter(tags=["events"])

# The triggers in migration 0003 decide, so that two requests at once cannot get around it.
REFUSALS = {
    REPORT_NOT_OUT_YET: "The report time has not passed yet, so there is no result to record",
    RESULT_EXISTS: "This question has a result already. To correct it, give a reason",
    NOTHING_TO_CORRECT: "This question has no result yet, so there is nothing to correct. "
    "Leave out the reason",
    ESTIMATE_NOT_A_NUMBER: "The estimate of this event is not a number. Correct the event first",
}


async def find_event(session: AsyncSession, event_id: int) -> EarningsEvent:
    event = await session.get(EarningsEvent, event_id, options=[joinedload(EarningsEvent.company)])
    if event is None:
        raise HTTPException(404, "No event with this id")
    return event


@router.post("/events/{event_id}/results", status_code=201)
async def add_result(event_id: int, body: ResultIn, session: Session) -> ResultOut:
    """Results never change. To correct one, record it again with a reason."""
    event = await find_event(session, event_id)
    result = Result(event_id=event.id, **body.model_dump(exclude={"source_url"}))
    result.source_url = str(body.source_url)
    if body.question == Question.BEATS_INDEX:
        # For the first result. A trigger gives a correction the index of what it corrects.
        result.index_name = event.company.home_index
    session.add(result)
    try:
        await session.commit()
    except DBAPIError as error:
        refusal = REFUSALS.get(error_code(error) or "")
        if refusal is None:
            raise
        raise HTTPException(409, refusal) from error
    await session.refresh(result)  # The numbers as they are stored, with all their places.
    return ResultOut.model_validate(result)


@router.get("/events/{event_id}/results")
async def list_results(event_id: int, session: Session) -> list[ResultOut]:
    """Newest first, with everything that was corrected later."""
    await find_event(session, event_id)
    results = await session.scalars(
        select(Result)
        .where(Result.event_id == event_id)
        .order_by(Result.recorded_at.desc(), Result.number.desc(), Result.id.desc())
    )
    return [ResultOut.model_validate(result) for result in results]


@router.get("/events/{event_id}/runs")
async def list_runs(
    event_id: int, session: Session, limit: Limit = 100, offset: Offset = 0
) -> list[EventRunOut]:
    """Newest first."""
    await find_event(session, event_id)
    spent = (
        select(func.coalesce(func.sum(AgentCall.cost_usd), 0))
        .where(AgentCall.run_id == Run.id)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(
            Run.id,
            Run.lineup_id,
            Lineup.name.label("lineup_name"),
            Run.status,
            Run.error,
            Run.started_at,
            Run.finished_at,
            Run.budget_usd,
            spent.label("spent_usd"),
        )
        .join(Lineup, Lineup.id == Run.lineup_id)
        .where(Run.event_id == event_id)
        .order_by(Run.started_at.desc(), Run.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [EventRunOut.model_validate(row) for row in rows]
