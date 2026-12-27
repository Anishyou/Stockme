import asyncio
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from stockme.api.lab_schemas import (
    BesideAllOut,
    BesideOut,
    CalibrationGroupOut,
    CalibrationOut,
    DuelOut,
    LeaderboardEntryOut,
    LeaderboardOut,
    NotSharedOut,
    ScoreboardOut,
    ScoreboardRowOut,
    VersionOut,
)
from stockme.db import Session, one_moment
from stockme.lab import summaries
from stockme.lab.beside import Beside, models_beside, set_beside, why
from stockme.lab.counting import LeftOut
from stockme.lab.market import load_market_prices
from stockme.lab.reading import compared_runs, with_readings
from stockme.lab.records import Records, Version, load_answers, load_records, with_prices
from stockme.lab.topics import Topic
from stockme.models import Forecast, Horizon, LevelKind, Question, Run, SubjectKind
from stockme.questions.price_only import NoChance

router = APIRouter(prefix="/lab", tags=["lab"])


def choose_topic(
    question: Question,
    horizon: Annotated[
        Horizon | None, Query(description="For closes_above, which needs it. Never mixed")
    ] = None,
    level: Annotated[
        LevelKind | None,
        Query(description="For closes_above. Without it last_close, which asks who goes up"),
    ] = None,
) -> Topic:
    if question is not Question.CLOSES_ABOVE:
        if horizon or level:
            raise HTTPException(422, "Only closes_above has a horizon and a level")
        return Topic(question)
    if horizon is None:
        raise HTTPException(422, "closes_above needs a horizon: week, month or quarter")
    return Topic(question, horizon, level or LevelKind.LAST_CLOSE)


ChosenTopic = Annotated[Topic, Depends(choose_topic)]
VersionKey = Annotated[str, Query(description="As the scoreboard names it", examples=["12:1"])]


@router.get("/scoreboard")
async def show_scoreboard(topic: ChosenTopic, session: Session, request: Request) -> ScoreboardOut:
    await one_moment(session)
    records = await load_records(session, topic)
    if about_prices := topic.kind is SubjectKind.PRICE:
        records = await with_prices(session, records, request.app.state.closes)
    await session.close()
    rows = await asyncio.to_thread(summaries.scoreboard, records)
    return ScoreboardOut(
        **shown_topic(topic),
        events_with_result=len(records.results),
        versions=[
            ScoreboardRowOut.model_validate(
                {
                    **version_fields(row.summary),
                    "runs": row.summary.version.runs,
                    "cost_usd": row.summary.version.cost_usd,
                    "mean_brier": row.mean_brier,
                    "base_rate": row.base_rate,
                    "without_base_rate": {
                        reason.value: row.without_base_rate[reason] for reason in NoChance
                    }
                    if about_prices
                    else None,
                }
            )
            for row in rows
        ],
    )


@router.get("/compare")
async def compare_two_versions(
    topic: ChosenTopic, first: VersionKey, second: VersionKey, session: Session
) -> DuelOut:
    if first == second:
        raise HTTPException(422, "Choose two different versions")
    await one_moment(session)
    records = await load_records(session, topic)
    one, two = find_version(records, first), find_version(records, second)
    if summaries.needs_readings(one, two):
        runs = compared_runs(records, first, [second])
        [records] = await with_readings(session, [records], runs)
    await session.close()
    duel = await asyncio.to_thread(summaries.compare_versions, records, one, two)
    return DuelOut.model_validate(
        {
            **shown_topic(topic),
            "first": version_fields(duel.first),
            "second": version_fields(duel.second),
            "different_estimates": duel.different_estimates,
            "different_sessions": only_for_prices(topic, duel.different_sessions),
            "answered_before": duel.answered_before,
            "different_documents": duel.different_documents,
            "before_saved": duel.before_saved,
            "comparison": duel.comparison,
            "further_results": duel.further_results,
        }
    )


@router.get("/beside")
async def set_beside_others(
    topic: ChosenTopic, version: VersionKey, session: Session, request: Request
) -> BesideAllOut:
    """Is it better than the base rate, Polymarket and one model alone? Each on the events that
    both answered."""
    await one_moment(session)
    records = await load_records(session, topic)
    chosen = find_version(records, version)
    others = [other.key for other in models_beside(records, chosen)]
    runs = compared_runs(records, version, others)
    [records] = await with_readings(session, [records], runs)
    if topic.kind is SubjectKind.PRICE:
        records = await with_prices(session, records, request.app.state.closes)
    markets = await load_market_prices(
        session,
        (Forecast.question == topic.question)
        & (Run.lineup_id == chosen.lineup_id)
        & (Run.prompt_version == chosen.prompt_version),
    )
    await session.close()
    summary, beside = await asyncio.to_thread(set_beside, records, topic.question, chosen, markets)
    return BesideAllOut(
        **shown_topic(topic),
        version=VersionOut(**version_fields(summary)),
        beside=[show_beside(topic.question, one) for one in beside],
    )


def show_beside(question: Question, one: Beside) -> BesideOut:
    return BesideOut.model_validate(
        {
            "who": one.who,
            "other": version_fields(one.other) if one.other else None,
            "mean_errors": one.mean_errors,
            "comparison": one.comparison,
            "further_results": one.further_results,
            "left_out": [
                NotSharedOut(reason=reason, events=events, text=why(question, reason))
                for reason, events in one.left_out.most_common()
            ],
        }
    )


@router.get("/calibration")
async def show_calibration(
    topic: ChosenTopic, version: VersionKey, session: Session
) -> CalibrationOut:
    records = await read_records(session, topic)
    report = await asyncio.to_thread(summaries.calibrate, records, find_version(records, version))
    return CalibrationOut(
        **shown_topic(topic),
        version=VersionOut(**version_fields(report.summary)),
        groups=[CalibrationGroupOut.model_validate(group) for group in report.groups],
    )


@router.get("/leaderboard")
async def show_leaderboard(
    topic: ChosenTopic,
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
    empty the board. Name the models to leave it out. Judges with an instruction of the owner only
    count with a `lineup_id`, where all of them have it: they say little about the model."""
    await one_moment(session)
    records = await load_records(session, topic)
    answers = await load_answers(session, topic.question, lineup_id)
    await session.close()
    ranking = await asyncio.to_thread(summaries.rank_models, records, answers, set(model or ()))
    board = ranking.board
    return LeaderboardOut(
        **shown_topic(topic),
        lineup_id=lineup_id,
        different_estimates=ranking.different_estimates,
        different_sessions=only_for_prices(topic, ranking.different_sessions),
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


async def read_records(session: Session, topic: Topic) -> Records:
    await one_moment(session)
    records = await load_records(session, topic)
    # Gives the connection back before the calculation starts.
    await session.close()
    return records


def only_for_prices(topic: Topic, count: int) -> int | None:
    return count if topic.kind is SubjectKind.PRICE else None


def shown_topic(topic: Topic) -> dict[str, Any]:
    return {"question": topic.question, "horizon": topic.horizon, "level": topic.level}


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
        "one_model": version.one_model,
        "made_from": version.made_from,
        "events": summary.events,
        "left_out": {reason.value: summary.left_out[reason] for reason in LeftOut},
    }
