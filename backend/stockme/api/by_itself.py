"""Forecasts that start by themselves, see docs/specs/044-forecasts-by-itself.md."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from stockme.api.by_itself_schemas import (
    DiaryOut,
    ForecastsByItselfOut,
    ForecastsCostOut,
    InTheWayOut,
    LineupId,
    NoSwitchOut,
    PlannedOut,
    SwitchForecastsIn,
)
from stockme.api.lineups import show_lineup
from stockme.api.runs import CurrentStarter
from stockme.api.schemas import LineupOut
from stockme.api.starting import Starter, highest
from stockme.by_itself.loop import foresee
from stockme.by_itself.outlook import DIARY, Outlook, Start, read, why
from stockme.by_itself.switch import read as read_switch
from stockme.db import Session, one_moment
from stockme.forecasting.calls import ANSWERS
from stockme.forecasting.monthly import foresee_refusal, wait_for_turn
from stockme.forecasting.obstacles import BlockedBy, Obstacle
from stockme.lab.glance import has_fakes
from stockme.lab.made_from import load_made_from
from stockme.lab.trials import load_dropped
from stockme.looking_back.desk import in_cents
from stockme.models import (
    EarningsEvent,
    ForecastSwitch,
    Lineup,
    NotStarted,
    PriceQuestion,
    Role,
    Run,
    RunStatus,
    StartNote,
    Subject,
    SubjectKind,
)
from stockme.providers import is_fake, split_model

router = APIRouter(prefix="/by-itself", tags=["forecasts by itself"])

CHANGED = (
    "This was switched somewhere else since this page was loaded, so your press changed nothing. "
    "The page shows how it is now"
)


@router.get("/{kind}")
async def show_forecasts_by_itself(kind: SubjectKind, session: Session) -> ForecastsByItselfOut:
    """The switch for the reports or for one price question a week, with what it plans and what
    has become of it."""
    await one_moment(session)
    outlook = await read(session, kind)
    now, last = outlook.switch.now, outlook.switch
    return ForecastsByItselfOut(
        is_on=now is not None,
        number=last.number,
        team=await _show_lineup(session, last.team),
        one_model=await _show_lineup(session, last.alone),
        since=now.since if now else None,
        at_most_usd=now.at_most_usd if now else None,
        plan=[_show_planned(outlook, start) for start in outlook.coming()],
        diary=await _show_diary(session, outlook),
    )


@router.get("/{kind}/cost")
async def estimate_forecasts_by_itself(
    kind: SubjectKind,
    team: LineupId,
    session: Session,
    starter: CurrentStarter,
    one_model: LineupId | None = None,
) -> ForecastsCostOut:
    """What the owner agrees to with the switch. Whether it fits into the month is only looked at
    once something is due, so the only refusals here are those that keep it from going on."""
    chosen = await _find(session, team, one_model)
    cost = await _work_out(session, chosen, starter)
    outlook = await read(session, kind)
    slots = outlook.expected(team)
    expected = len(slots)
    now = outlook.switch.now
    agreed = now.at_most_usd if now and (now.team, now.alone) == (team, one_model) else None
    return ForecastsCostOut(
        usual_usd=cost.usual[0],
        one_model_usual_usd=cost.usual[1] if chosen.alone else None,
        at_most_usd=cost.most_of_one,
        expected=expected,
        due_now=any(slot.window.opens <= outlook.now for slot in slots),
        week_usual_usd=_times(expected, cost.usual),
        week_at_most_usd=_times(expected, cost.can_spend(agreed)),
        refusal=NoSwitchOut(text=cost.obstacle.text, code=cost.obstacle.word)
        if cost.obstacle
        else None,
    )


@router.put("/{kind}", response_model=ForecastsByItselfOut)
async def switch_forecasts_by_itself(
    kind: SubjectKind, body: SwitchForecastsIn, session: Session, starter: CurrentStarter
) -> ForecastsByItselfOut | JSONResponse:
    """A run that is at work goes on. Another team or one model begins a new time: nothing that
    came before is taken up. It is refused if a run can cost more by now than the owner has seen, or
    if somebody pressed the switch since the owner has seen it."""
    chosen = await _find(session, body.team, body.one_model)
    agreed = await _agree(session, chosen, body.at_most_usd, starter) if body.is_on else None
    await wait_for_turn(session)  # A start or another press that is just happening ends before.
    last = await read_switch(session, kind)
    team, alone = body.team, body.one_model
    if last.number != body.seen:
        if body.is_on:
            return JSONResponse({"detail": CHANGED, "code": "changed_elsewhere"}, 409)
        # Switching off always works. It is about whoever is on, and not about an older team.
        team, alone = last.team or team, last.alone
    session.add(
        ForecastSwitch(
            kind=kind,
            is_on=body.is_on,
            lineup_id=team,
            alone_id=alone,
            at_most_usd=agreed,
        )
    )
    await session.commit()
    return await show_forecasts_by_itself(kind, session)


@dataclass(frozen=True)
class Chosen:
    team: Lineup
    alone: Lineup | None

    @property
    def lineups(self) -> list[Lineup]:
        return [self.team, *([self.alone] if self.alone else [])]

    @property
    def models(self) -> set[str]:
        return {agent.model for lineup in self.lineups for agent in lineup.agents}


@dataclass(frozen=True)
class Cost:
    usual: list[Decimal | None]  # Of the team, and of one model alone if there is one.
    most: list[Decimal | None]
    obstacle: Obstacle | None

    @property
    def most_of_one(self) -> Decimal | None:
        known = [most for most in self.most if most is not None]
        return max(known) if len(known) == len(self.most) else None

    def can_spend(self, agreed: Decimal | None) -> list[Decimal | None]:
        """The most that a run of the team and one of one model alone can spend. The team may use
        all of the amount, however little it is foreseen to need. One model has money for a second
        answer. `agreed` is the amount for these agents while the switch is on: it can be higher
        than what is foreseen by now."""
        if self.most_of_one is None:
            return [None for _ in self.most]
        limit = max(self.most_of_one, agreed or Decimal(0))
        _, *alone = self.most
        return [limit, *(None if one is None else min(limit, ANSWERS * one) for one in alone)]


async def _find(session: AsyncSession, team: int, alone: int | None) -> Chosen:
    found = {
        lineup.id: lineup
        for lineup in await session.scalars(
            select(Lineup).where(Lineup.id.in_([team, alone])).options(selectinload(Lineup.agents))
        )
    }
    if team not in found or (alone and alone not in found):
        raise HTTPException(404, "No team with this id")
    chosen = Chosen(found[team], found[alone] if alone else None)
    if chosen.alone:
        if [agent.role for agent in chosen.alone.agents] != [Role.JUDGE]:
            raise HTTPException(422, "One model alone is a single judge")
        if chosen.alone.instructions:
            raise HTTPException(
                422,
                "One model alone has no instruction, because teams are measured against the plain "
                "model. A single judge with an instruction can be chosen as the team",
            )
        if alone == team:
            raise HTTPException(422, "The team is one model alone already")
        if len({any(is_fake(a.model) for a in lineup.agents) for lineup in chosen.lineups}) > 1:
            raise HTTPException(
                422, "Fake and real models are not compared, so both have to be fake or both real"
            )
    return chosen


async def _work_out(session: AsyncSession, chosen: Chosen, starter: Starter) -> Cost:
    if all(is_fake(model) for model in chosen.models):
        free: list[Decimal | None] = [Decimal(0) for _ in chosen.lineups]
        return Cost(free, free, None)
    prices = [await foresee(lineup, starter) for lineup in chosen.lineups]
    return Cost(
        [price.usual_usd for price in prices],
        [highest(price, starter) for price in prices],
        await _find_obstacle(session, chosen.models, starter)
        or next(
            (
                Obstacle(word, text)
                for price in prices
                for word, text in (
                    (BlockedBy.NO_PRICE, price.refused),
                    (BlockedBy.OVER_RUN_BUDGET, price.too_dear),
                    (BlockedBy.NO_PRICE, price.warnings[0] if price.usual_usd is None else None),
                )
                if text
            ),
            None,
        ),
    )


async def _find_obstacle(
    session: AsyncSession, models: Iterable[str], starter: Starter
) -> Obstacle | None:
    """Nothing has to fit yet, but there has to be a key and a budget."""
    providers = starter.runner.tools.providers
    if missing := sorted({split_model(model)[0] for model in models} - providers.keys()):
        return Obstacle(BlockedBy.NO_KEY, f"No API key is set for: {', '.join(missing)}")
    return await foresee_refusal(session, set(models), Decimal(0), providers)


async def _agree(
    session: AsyncSession, chosen: Chosen, seen: Decimal | None, starter: Starter
) -> Decimal | None:
    """The amount for one run that is kept with the switch, or None if all models are fake."""
    if all(is_fake(model) for model in chosen.models):
        return None
    if seen is None:
        raise HTTPException(
            422, "A team that costs money needs at_most_usd, the amount that was shown"
        )
    cost, agreed = await _work_out(session, chosen, starter), in_cents(seen)
    if cost.obstacle or cost.most_of_one is None:
        raise HTTPException(409, cost.obstacle.text if cost.obstacle else "The cost is not known")
    if cost.most_of_one > agreed:
        raise HTTPException(
            409,
            f"Nothing has changed, because the price has risen: one run can now cost up to "
            f"${cost.most_of_one:,}, and not ${agreed:,}. Press again if you agree",
        )
    return min(agreed, in_cents(starter.run_budget_usd))


def _times(number: int, amounts: Iterable[Decimal | None]) -> Decimal | None:
    total = Decimal(0)
    for amount in amounts:
        if amount is None:
            return None
        total += number * amount
    return total


async def _show_lineup(session: AsyncSession, lineup_id: int | None) -> LineupOut | None:
    if lineup_id is None:
        return None
    lineup = await session.get_one(Lineup, lineup_id, options=[selectinload(Lineup.agents)])
    made_from = await load_made_from(session, [lineup_id])
    dropped = lineup_id in await load_dropped(session)
    return show_lineup(lineup, made_from.get(lineup_id), dropped=dropped)


def _show_planned(outlook: Outlook, start: Start) -> PlannedOut:
    slot, note = start.slot, outlook.in_the_way(start)
    after = start.after.subject_id if start.after else None
    return PlannedOut(
        company_id=slot.company.id,
        company=slot.company.name,
        subject_id=slot.event.id if slot.event else after,
        period=slot.event.period if slot.event else None,
        lineup_id=start.lineup_id,
        one_model=start.after is not None,
        report_at=slot.event.report_at if slot.event else None,
        opens_at=slot.window.opens,
        ends_at=slot.window.ends,
        in_the_way=_show_note(note) if note else None,
    )


def _show_note(note: StartNote) -> InTheWayOut:
    return InTheWayOut(reason=NotStarted(note.reason), text=note.text, agree_usd=note.agree_usd)


async def _show_diary(session: AsyncSession, outlook: Outlook) -> list[DiaryOut]:
    names: dict[int, tuple[str, bool]] = {
        number: (name, made_up)
        for number, name, made_up in await session.execute(
            select(Lineup.id, Lineup.name, has_fakes(Lineup.id))
        )
    }
    missed = []
    for start in outlook.missed():
        slot, note = start.slot, outlook.last_note(start)
        name, made_up = names[start.lineup_id]
        missed.append(
            DiaryOut(
                company_id=slot.company.id,
                company=slot.company.name,
                subject_id=slot.event.id if slot.event else None,
                period=slot.event.period if slot.event else None,
                lineup_id=start.lineup_id,
                one_model=start.after is not None,
                at=slot.window.ends,
                by_hand=False,
                run_id=None,
                status=None,
                team=name,
                made_up=made_up,
                missed_because=why(start, note),
                text=note.text if note else None,
                try_until=None,
            )
        )
    by_hand = {one.run.id: one.one_model for one in outlook.by_hand()}
    recent = Run.by_itself & (Run.started_at > outlook.now - DIARY)
    runs = await session.scalars(
        select(Run)
        .join(Subject, Subject.id == Run.event_id)
        .where(recent | Run.id.in_(by_hand), Subject.kind == outlook.kind)
        .options(
            joinedload(Run.event).joinedload(EarningsEvent.company),
            joinedload(Run.price_question).joinedload(PriceQuestion.company),
        )
    )
    until = outlook.try_until()
    started = [
        _show_started(
            run,
            *names[run.lineup_id],
            one_model=by_hand[run.id] if run.id in by_hand else _is_one_model(outlook, run),
            until=until.get(run.id),
        )
        for run in runs
    ]
    return sorted([*started, *missed], key=lambda entry: entry.at, reverse=True)


def _is_one_model(outlook: Outlook, run: Run) -> bool:
    time = outlook.switch.at(run.started_at)
    return time is not None and run.lineup_id == time.alone


def _show_started(
    run: Run, name: str, made_up: bool, *, one_model: bool, until: datetime | None
) -> DiaryOut:
    about = run.price_question or run.event
    assert about is not None  # noqa: S101  (a run has one of the two)
    return DiaryOut(
        company_id=about.company.id,
        company=about.company.name,
        subject_id=about.id,
        period=run.event.period if run.event else None,
        lineup_id=run.lineup_id,
        one_model=one_model,
        at=run.started_at,
        by_hand=not run.by_itself,
        run_id=run.id,
        status=RunStatus(run.status),
        team=name,
        made_up=made_up,
        missed_because=None,
        text=run.error,
        try_until=until,
    )
