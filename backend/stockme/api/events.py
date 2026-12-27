from collections import defaultdict

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from stockme.api.companies import Limit, Offset
from stockme.api.event_schemas import EventRunOut, ResultIn, ResultOut
from stockme.api.schemas import known_currency
from stockme.db import (
    ESTIMATE_NOT_A_NUMBER,
    NOTHING_TO_CORRECT,
    REPORT_NOT_OUT_YET,
    RESULT_EXISTS,
    Session,
    error_code,
    one_moment,
)
from stockme.lab.counting import first_to_lock
from stockme.lab.glance import has_fakes
from stockme.lab.made_from import load_made_from
from stockme.lab.records import load_forecasts, version_key
from stockme.models import AgentCall, EarningsEvent, Forecast, Lineup, Question, Result, Run

router = APIRouter(tags=["events"])

# The triggers in migration 0003 decide, so that two requests at once cannot get around it.
REFUSALS = {
    REPORT_NOT_OUT_YET: "The report time has not passed yet, so there is no result to record",
    RESULT_EXISTS: "This question has a result already. To correct it, give a reason "
    "and the number of the result that you correct",
    NOTHING_TO_CORRECT: "This question has no result yet, so there is nothing to correct. "
    "Leave out the reason and what it corrects",
    ESTIMATE_NOT_A_NUMBER: "The estimate of this event is not a number. Correct the event first",
}


async def find_event(session: AsyncSession, event_id: int) -> EarningsEvent:
    event = await session.get(EarningsEvent, event_id, options=[joinedload(EarningsEvent.company)])
    if event is None:
        raise HTTPException(404, "No event with this id")
    return event


@router.post("/events/{event_id}/results", status_code=201)
async def add_result(event_id: int, body: ResultIn, session: Session) -> ResultOut:
    """Results never change. To correct one, record it again with a reason and the number of
    the one that it corrects."""
    event = await find_event(session, event_id)
    if body.question == Question.EPS_BEAT and body.currency != event.currency:
        # Whatever the event was stored with stays possible, or it could never get a result.
        try:
            known_currency(body.currency)
        except ValueError as error:
            raise HTTPException(422, f"currency: {error}") from None
    result = Result(event_id=event.id, **body.model_dump(exclude={"source_url", "corrects"}))
    result.source_url = str(body.source_url)
    if body.question == Question.BEATS_INDEX:
        # For the first result. A trigger gives a correction the index of what it corrects.
        result.index_name = event.company.home_index
    session.add(result)
    try:
        await session.flush()
        # The database numbers the results while it holds the event, until the commit. So
        # the number tells for sure what this one follows, also with two at the same moment.
        newest = result.number - 1
        if body.corrects is not None and body.corrects != newest:
            await session.rollback()
            raise HTTPException(
                409,
                f"The newest result of this question is number {newest}, not {body.corrects}. "
                "Look at it before you correct it",
            )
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
    await one_moment(session)
    await find_event(session, event_id)
    return await runs_about(session, event_id, limit, offset)


async def runs_about(
    session: AsyncSession, subject_id: int, limit: int, offset: int
) -> list[EventRunOut]:
    """Of a report or of a price question."""
    spent = (
        select(func.coalesce(func.sum(AgentCall.cost_usd), 0))
        .where(AgentCall.run_id == Run.id)
        .scalar_subquery()
    )
    locked_at = (
        select(func.min(Forecast.locked_at)).where(Forecast.run_id == Run.id).scalar_subquery()
    )
    rows = await session.execute(
        select(
            Run.id,
            Run.lineup_id,
            Lineup.name.label("lineup_name"),
            has_fakes(Run.lineup_id).label("made_up"),
            Run.prompt_version,
            Run.by_itself,
            Run.status,
            Run.error,
            Run.started_at,
            Run.finished_at,
            Run.budget_usd,
            spent.label("spent_usd"),
            locked_at.label("locked_at"),
        )
        .join(Lineup, Lineup.id == Run.lineup_id)
        .where(Run.event_id == subject_id)
        .order_by(Run.started_at.desc(), Run.id.desc())
        .limit(limit)
        .offset(offset)
    )
    # Of all runs of the event, also those on another page of the list.
    counts_for: defaultdict[int, list[Question]] = defaultdict(list)
    forecasts = await load_forecasts(session, Forecast.event_id == subject_id)
    for question, own in forecasts.items():
        first = first_to_lock(own)
        for forecast in own:
            if forecast.id in first:
                counts_for[forecast.run_id].append(question)
    found = rows.all()
    made_from = await load_made_from(session, {row.lineup_id for row in found})
    return [
        EventRunOut.model_validate(
            {
                **row._mapping,
                "made_from": made_from.get(row.lineup_id),
                "version": row.prompt_version and version_key(row.lineup_id, row.prompt_version),
                "counts_for": counts_for[row.id],
            }
        )
        for row in found
    ]
