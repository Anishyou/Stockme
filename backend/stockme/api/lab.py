import asyncio
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query

from stockme.api.lab_schemas import (
    CalibrationGroupOut,
    CalibrationOut,
    DuelOut,
    LeaderboardEntryOut,
    LeaderboardOut,
    ScoreboardOut,
    ScoreboardRowOut,
    VersionOut,
)
from stockme.db import Session
from stockme.lab import summaries
from stockme.lab.counting import LeftOut
from stockme.lab.records import Records, Version, load_answers, load_records, one_moment
from stockme.models import Question

router = APIRouter(prefix="/lab", tags=["lab"])

VersionKey = Annotated[str, Query(description="As the scoreboard names it", examples=["12:1"])]


@router.get("/scoreboard")
async def show_scoreboard(question: Question, session: Session) -> ScoreboardOut:
    records = await read_records(session, question)
    rows = await asyncio.to_thread(summaries.scoreboard, records)
    return ScoreboardOut(
        question=question,
        events_with_result=len(records.results),
        versions=[
            ScoreboardRowOut.model_validate(
                {
                    **version_fields(row.summary),
                    "runs": row.summary.version.runs,
                    "cost_usd": row.summary.version.cost_usd,
                    "mean_brier": row.mean_brier,
                    "base_rate": row.base_rate,
                }
            )
            for row in rows
        ],
    )


@router.get("/compare")
async def compare_two_versions(
    question: Question, first: VersionKey, second: VersionKey, session: Session
) -> DuelOut:
    if first == second:
        raise HTTPException(422, "Choose two different versions")
    records = await read_records(session, question)
    duel = await asyncio.to_thread(
        summaries.compare_versions,
        records,
        find_version(records, first),
        find_version(records, second),
    )
    return DuelOut.model_validate(
        {
            "question": question,
            "first": version_fields(duel.first),
            "second": version_fields(duel.second),
            "different_estimates": duel.different_estimates,
            "comparison": duel.comparison,
            "further_results": duel.further_results,
        }
    )


@router.get("/calibration")
async def show_calibration(
    question: Question, version: VersionKey, session: Session
) -> CalibrationOut:
    records = await read_records(session, question)
    report = await asyncio.to_thread(summaries.calibrate, records, find_version(records, version))
    return CalibrationOut(
        question=question,
        version=VersionOut(**version_fields(report.summary)),
        groups=[CalibrationGroupOut.model_validate(group) for group in report.groups],
    )


@router.get("/leaderboard")
async def show_leaderboard(
    question: Question,
    session: Session,
    model: Annotated[
        list[str] | None, Query(description="Only these models. Without any, all that judged")
    ] = None,
    lineup_id: Annotated[
        int | None,
        Query(description="Only this lineup, whose judges all read the same material"),
    ] = None,
) -> LeaderboardOut:
    """Only events that every listed model judged count, so one rarely used model can
    empty the board. Name the models to leave it out."""
    await one_moment(session)
    records = await load_records(session, question)
    answers = await load_answers(session, question, lineup_id)
    await session.close()
    ranking = await asyncio.to_thread(summaries.rank_models, records, answers, set(model or ()))
    board = ranking.board
    return LeaderboardOut(
        question=question,
        lineup_id=lineup_id,
        different_estimates=ranking.different_estimates,
        shared_events=board.shared_events,
        clusters=board.clusters,
        not_ranked_because=board.not_ranked_because,
        entries=[
            LeaderboardEntryOut.model_validate(
                asdict(entry)
                | {
                    "cost_per_event_usd": ranking.costs[entry.model].per_event,
                    "cost_unclear": ranking.costs[entry.model].unclear,
                }
            )
            for entry in board.entries
        ],
    )


async def read_records(session: Session, question: Question) -> Records:
    await one_moment(session)
    records = await load_records(session, question)
    # Gives the connection back before the calculation starts.
    await session.close()
    return records


def find_version(records: Records, key: str) -> Version:
    for version in records.versions:
        if version.key == key:
            return version
    raise HTTPException(404, f"No run belongs to a version called {key}")


def version_fields(summary: summaries.VersionSummary) -> dict[str, Any]:
    version = summary.version
    return {
        "version": version.key,
        "lineup_id": version.lineup_id,
        "lineup_name": version.lineup_name,
        "prompt_version": version.prompt_version,
        "events": summary.events,
        "left_out": {reason.value: summary.left_out[reason] for reason in LeftOut},
    }
