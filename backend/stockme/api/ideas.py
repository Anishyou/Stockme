"""Testing an idea: the owner saves a new version of a team, both are asked the same, and the owner
says how the test ends. See docs/specs/045-test-an-idea.md.

The save here is the only way for text into the prompts of a team.
"""

import asyncio
import re
from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import datetime

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from stockme.api.chat import show_estimate
from stockme.api.idea_schemas import (
    NewVersionIn,
    OtherVersionOut,
    VersionDecisionIn,
    VersionDecisionOut,
)
from stockme.api.lab import ChosenTopic, shown_topic
from stockme.api.lab_schemas import IdeaTestOut, IdeaTestsOut
from stockme.api.lineups import SAVING_A_LINEUP, show_lineup
from stockme.api.runs import (
    CurrentDesk,
    CurrentRunner,
    SettingsInUse,
)
from stockme.api.same_reading import documents_of
from stockme.api.saved_teams import show_made_from
from stockme.api.schemas import LineupOut
from stockme.api.starting import Reading, Ready, foresee_cost
from stockme.by_itself.switch import read as read_switch
from stockme.db import Session, database_clock, one_moment
from stockme.forecasting.instructions import WHOLE_TEAM
from stockme.forecasting.monthly import foresee_refusal
from stockme.forecasting.price_prompts import PRICE_PROMPT_VERSION
from stockme.forecasting.prompts import PROMPT_VERSION
from stockme.lab.beside import WHY, NoAnswer, unequal
from stockme.lab.made_from import load_made_from
from stockme.lab.reading import compared_runs, load_fingerprints, with_readings
from stockme.lab.records import load_forecasts, load_records
from stockme.lab.trials import (
    Trial,
    judge_trials,
    load_decisions,
    load_dropped,
    load_new_versions,
    pair_of,
)
from stockme.looking_back.common import load_decisions as load_idea_decisions
from stockme.models import (
    Country,
    DecidedVersion,
    EarningsEvent,
    Forecast,
    IdeaDecision,
    Lineup,
    LineupAgent,
    LookBack,
    PriceQuestion,
    Run,
    RunStatus,
    SubjectKind,
    VersionDecision,
)
from stockme.providers import Providers, split_model
from stockme.questions.calendar import EXCHANGES

router = APIRouter(tags=["ideas"])

OWN_ENDING = re.compile(r", with (?:an instruction|\d+ instructions)$")
LONGEST_NAME = 200
BEFORE_SAVED = "At least one of the two answered before the new version was saved"


@router.post(
    "/looking-back/ideas/{look_back_id}/version",
    status_code=201,
    responses={200: {"model": LineupOut, "description": "Exactly this was saved before"}},
)
async def save_new_version(
    look_back_id: int, body: NewVersionIn, session: Session, response: Response
) -> LineupOut:
    """The same agents with one more instruction, as the owner has read and written it. It is a
    team of its own from then on, and never changes. Nothing runs."""
    await session.execute(select(func.pg_advisory_xact_lock(SAVING_A_LINEUP)))
    idea = await session.get(LookBack, look_back_id)
    if idea is None or idea.idea_change is None:
        raise HTTPException(404, "No idea with this number")
    decided = (await load_idea_decisions(session)).get(look_back_id)
    if decided is not IdeaDecision.WORTH_TESTING:
        raise HTTPException(409, "Mark this idea as worth testing first")
    old = await session.get(Lineup, body.lineup_id, options=[selectinload(Lineup.agents)])
    if old is None:
        raise HTTPException(404, "No team with this id")
    if body.agent not in {WHOLE_TEAM, *(agent.role for agent in old.agents)}:
        raise HTTPException(422, f"This team has no agent for {body.agent}, so nobody to instruct")
    # With judges alone, "team" and "judge" are the same prompts, which must not get two numbers.
    [agent, *others] = {agent.role for agent in old.agents}
    instructed = body.agent if others else agent

    instructions = [*old.instructions, {"agent": instructed, "text": body.instruction}]
    known = await session.scalar(
        select(Lineup)
        .where(Lineup.based_on_id == old.id, Lineup.instructions == instructions)
        .options(selectinload(Lineup.agents))
    )
    if known is None:
        known = Lineup(
            name=_name(old.name, len(instructions)),
            based_on_id=old.id,
            instructions=instructions,
            look_back_id=look_back_id,
            expected_effect=body.expected_effect,
            agents=[
                LineupAgent(position=agent.position, role=agent.role, model=agent.model)
                for agent in old.agents
            ],
        )
        session.add(known)
        await session.commit()
        await session.refresh(known, ["created_at"])  # The database says when it was saved.
    elif (known.look_back_id, known.expected_effect) == (look_back_id, body.expected_effect):
        response.status_code = 200
    else:
        raise HTTPException(
            409,
            f"Nothing new was saved, because team {known.id} already is this team with exactly "
            "this instruction. It keeps the expected effect and the idea that it was saved with",
        )
    made_from = await load_made_from(session, [known.id])
    dropped = known.id in await load_dropped(session)
    return show_lineup(known, made_from[known.id], dropped=dropped)


def _name(old: str, number: int) -> str:
    ending = f", with {'an instruction' if number == 1 else f'{number} instructions'}"
    return f"{OWN_ENDING.sub('', old)[: LONGEST_NAME - len(ending)]}{ending}"


@router.get("/lab/tests")
async def list_tests(topic: ChosenTopic, session: Session) -> IdeaTestsOut:
    """Each new version beside the team that it was made from, for one kind of question. Those not
    decided yet come first."""
    await one_moment(session)
    versions = await load_new_versions(session)
    switches = [(await read_switch(session, kind)).now for kind in SubjectKind]
    by_itself = {now.team for now in switches if now}
    records = await load_records(session, topic)
    wording = PRICE_PROMPT_VERSION if topic.kind is SubjectKind.PRICE else PROMPT_VERSION
    runs: set[int] = set()
    for new in versions:
        one, two = pair_of(records, new, wording)
        runs |= compared_runs(records, one.key, [two.key])
    [records] = await with_readings(session, [records], runs)
    await session.close()
    trials = await asyncio.to_thread(judge_trials, records, versions, wording)
    return IdeaTestsOut(
        **shown_topic(topic),
        tests=[_show_trial(trial, by_itself) for trial in trials],
    )


def _show_trial(trial: Trial, by_itself: Collection[int]) -> IdeaTestOut:
    new, duel = trial.new, trial.duel
    left_out = {
        BEFORE_SAVED: duel.before_saved,
        WHY[NoAnswer.DIFFERENT_ESTIMATES]: duel.different_estimates,
        WHY[NoAnswer.ANSWERED_BEFORE]: duel.answered_before,
        WHY[NoAnswer.DIFFERENT_SESSIONS]: duel.different_sessions,
        WHY[NoAnswer.DIFFERENT_DOCUMENTS]: duel.different_documents,
    }
    return IdeaTestOut.model_validate(
        {
            "lineup_id": new.lineup_id,
            "lineup_name": new.name,
            "made_from": new.made_from,
            "made_up": new.made_up,
            "decision": new.decision,
            "starts_by_itself": new.lineup_id in by_itself,
            "decided_at": new.decided_at,
            "waiting": trial.waiting,
            "left_out": [{"events": n, "text": text} for text, n in left_out.items() if n],
            "comparison": duel.comparison,
            "further_results": duel.further_results,
        }
    )


@router.put("/lab/tests/{lineup_id}")
async def end_test(lineup_id: int, body: VersionDecisionIn, session: Session) -> VersionDecisionOut:
    """`keep` and `drop` end the test: nobody is offered to ask both teams any more. Nothing else
    changes, and `open` takes it back. Earlier decisions are kept."""
    lineup = await session.get(Lineup, lineup_id)
    if lineup is None or lineup.based_on_id is None:
        raise HTTPException(404, "No test with this number")
    decided = DecidedVersion(lineup_id=lineup_id, decision=body.decision)
    session.add(decided)
    await session.commit()
    await session.refresh(decided)
    return VersionDecisionOut(decision=body.decision, decided_at=decided.decided_at)


@router.get("/runs/{run_id}/other-versions")
async def show_other_versions(
    run_id: int, session: Session, settings: SettingsInUse, runner: CurrentRunner, desk: CurrentDesk
) -> list[OtherVersionOut]:
    """Who else could answer the question of this run for a test that is still open: the team that
    its team was made from, and the new versions of it. With what it would cost. It is empty as
    long as this run has not locked, once it is too late, and for a run that does not count for its
    team. To ask one, start a run of it with `documents_of_run`."""
    run = await session.get(
        Run,
        run_id,
        options=[
            joinedload(Run.event).joinedload(EarningsEvent.company),
            joinedload(Run.price_question).joinedload(PriceQuestion.company),
        ],
    )
    if run is None:
        raise HTTPException(404, "No run with this id")
    subject = run.event or run.price_question
    others = await _others(session, run.lineup_id)
    locked_at = await _counted_since(session, run) if others else None
    now = await database_clock(session)
    if subject is None or locked_at is None or _deadline(subject) <= now:
        return []
    made_from = await load_made_from(session, [run.lineup_id, *(one.id for one in others)])
    reading = Reading.of_run(await documents_of(session, run.id, subject.id))
    shown = []
    for other in others:
        there = await _answer_of(session, run, other.id)
        # Of the two, the one that was made from the other is always the younger one.
        saved_at = made_from[max(run.lineup_id, other.id)].saved_at
        price = await foresee_cost(
            Ready(other, settings.run_budget_usd, own_budget=False),
            subject,
            reading,
            desk.ask_prices,
        )
        if there is None:
            reason = _why_it_would_not_count(run, subject, locked_at, saved_at, now)
        else:
            reason = await _why_it_does_not_count(session, run.id, there, saved_at)
        if there is None and reason is None:
            models = {agent.model for agent in other.agents}
            reason = _why_no_key(models, runner.tools.providers)
            if reason is None:
                refusal = await foresee_refusal(
                    session, models, price.budget_usd, runner.tools.providers
                )
                reason = refusal.text if refusal else price.refused or price.too_dear
        shown.append(
            OtherVersionOut(
                lineup_id=other.id,
                lineup_name=other.name,
                made_from=show_made_from(made_from.get(other.id)),
                run_id=there,
                estimate=show_estimate(price),
                can_start=there is None and reason is None,
                reason=reason,
            )
        )
    return shown


async def _others(session: AsyncSession, lineup_id: int) -> Sequence[Lineup]:
    """The other side of each open test, the oldest first."""
    decided = await load_decisions(session)
    ended = {number for number, (what, _) in decided.items() if what is not VersionDecision.OPEN}
    own = await session.get_one(Lineup, lineup_id)
    of_own_test = own.based_on_id if own.id not in ended else None
    found = await session.scalars(
        select(Lineup)
        .where(
            or_(
                Lineup.id == of_own_test,
                (Lineup.based_on_id == lineup_id) & Lineup.id.not_in(ended),
            )
        )
        .options(selectinload(Lineup.agents))
        .order_by(Lineup.id)
    )
    return found.all()


async def _counted_since(session: AsyncSession, run: Run) -> datetime | None:
    """When this run locked, if it was the first of its version, with the wording of today."""
    if run.prompt_version != (PRICE_PROMPT_VERSION if run.price_question else PROMPT_VERSION):
        return None
    first = (
        await session.execute(
            select(Forecast.run_id, Forecast.locked_at)
            .join(Run, Run.id == Forecast.run_id)
            .where(
                Run.event_id == run.event_id,
                Run.lineup_id == run.lineup_id,
                Run.prompt_version == run.prompt_version,
            )
            .order_by(Forecast.locked_at, Forecast.id)
            .limit(1)
        )
    ).one_or_none()
    return first.locked_at if first and first.run_id == run.id else None


async def _answer_of(session: AsyncSession, run: Run, lineup_id: int) -> int | None:
    """The run of this team that was the first to answer the same question, or is at work on it."""
    locked_at = (
        select(func.min(Forecast.locked_at)).where(Forecast.run_id == Run.id).scalar_subquery()
    )
    found: int | None = await session.scalar(
        select(Run.id)
        .where(
            Run.event_id == run.event_id,
            Run.lineup_id == lineup_id,
            Run.prompt_version == run.prompt_version,
            or_(locked_at.is_not(None), Run.status == RunStatus.RUNNING),
        )
        .order_by(locked_at.asc().nulls_last(), Run.id)
        .limit(1)
    )
    return found


async def _why_it_does_not_count(
    session: AsyncSession, run_id: int, other_id: int, saved_at: datetime
) -> str | None:
    """By the rules of the Lab, for two that have both been asked. Nothing is known of a run that is
    still at work."""
    read = await load_fingerprints(session, [run_id, other_id])
    reasons = []
    for forecasts in (
        await load_forecasts(session, Forecast.run_id.in_([run_id, other_id]))
    ).values():
        if len(forecasts) < 2:
            continue
        one, two = (replace(forecast, read=read.get(forecast.run_id)) for forecast in forecasts)
        if min(one.locked_at, two.locked_at) <= saved_at:
            return BEFORE_SAVED
        unlike = unequal(one, two, ())
        reasons.append(WHY[unlike] if unlike else None)
    return next(iter(reasons), None) if all(reasons) else None


def _deadline(subject: EarningsEvent | PriceQuestion) -> datetime:
    return subject.lock_before if isinstance(subject, PriceQuestion) else subject.report_at


def _why_it_would_not_count(
    run: Run,
    subject: EarningsEvent | PriceQuestion,
    locked_at: datetime,
    saved_at: datetime,
    now: datetime,
) -> str | None:
    if locked_at <= saved_at:
        return (
            "This forecast is from before the new version was saved, so the question cannot count "
            "for the test"
        )
    if isinstance(subject, PriceQuestion):
        exchange = EXCHANGES[Country(subject.company.country)]
        day = subject.last_close_day
        if exchange.bells_since(day, locked_at) != exchange.bells_since(day, now):
            return (
                "The exchange has opened or closed since this forecast, so the other team could "
                "know more, and the question cannot count for the test"
            )
        return None
    asked = (run.eps_estimate, run.eps_basis, run.currency)
    if asked != (subject.eps_estimate, subject.eps_basis, subject.currency):
        return (
            "The estimate has changed since this forecast, so the other team would be asked "
            "something else"
        )
    return None


def _why_no_key(models: set[str], providers: Providers) -> str | None:
    missing = sorted({split_model(model)[0] for model in models} - providers.keys())
    return f"No API key is set for: {', '.join(missing)}" if missing else None
