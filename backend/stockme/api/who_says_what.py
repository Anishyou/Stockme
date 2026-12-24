"""One question, and what our agents, Polymarket and one model alone said about it. It only
reads. The rules are in stockme/lab/who.py and docs/specs/034-comparison.md."""

from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.api.events import find_event
from stockme.api.market_schemas import MarketOut, show_market
from stockme.api.price_questions import find_question
from stockme.api.runs import CurrentRunner, database_clock
from stockme.api.schemas import VERSION, Plain
from stockme.db import Session, one_moment
from stockme.lab.market import load_market_prices
from stockme.lab.reading import with_readings
from stockme.lab.records import LINEUPS, Asked, LockedForecast, Records, load_event
from stockme.lab.who import (
    Chance,
    Chosen,
    ModelStatus,
    Voice,
    WhoSaysWhat,
    choose,
    who_says_what,
)
from stockme.markets import MarketPrice
from stockme.models import (
    REPORT_QUESTIONS,
    Country,
    Forecast,
    Question,
    Run,
    RunStatus,
)
from stockme.questions.calendar import EXCHANGES

router = APIRouter(tags=["who says what"])


class SayingOut(BaseModel):
    chance: Plain | None = Field(description="Of a yes, from 0 to 1. Null if there is none")
    counts: bool = Field(
        description="Whether it takes part in who was closer. A chance that does not count is "
        "still shown, together with its note"
    )
    note: str | None = Field(description="Why there is no chance, or why it does not count")
    off_by: float | None = Field(
        description="Once the answer is known: how many points of 100 it was away from it, by "
        "the percent that a page shows. It is whole, but for a chance that a page shows with more "
        "digits, such as 49.6%"
    )


class AgentsSayOut(SayingOut):
    run_id: int | None = Field(description="These are null as long as no team has locked")
    version: str | None = Field(description=VERSION, examples=["12:p1"])
    locked_at: datetime | None
    versions: int = Field(description="How many teams have locked. This is the first of them")


class PolymarketSaysOut(SayingOut):
    market: MarketOut | None = Field(
        description="The price as it was saved right after the lock, with its flag for little "
        "trading, or the reason for having none as a fixed word. Null before a forecast has "
        "locked, and for beats_index"
    )


class OneModelSaysOut(SayingOut):
    status: ModelStatus = Field(
        description="locked: it has answered. running: it is at work, and its answer will take "
        "this place. other_question: it was asked about another estimate or index than the agents. "
        "none: nobody has asked it"
    )
    model: str | None = Field(description="Who answered", examples=["openrouter:vendor/model"])
    run_id: int | None
    version: str | None = Field(description=VERSION, examples=["14:p1"])
    locked_at: datetime | None
    can_ask: bool = Field(
        description="Whether the answer of a further model alone would take this place. Also true "
        "if one has answered before the agents and cannot be compared. Such a run has a single "
        "judge and nobody else. It costs money, so it never starts by itself"
    )
    would_count: bool = Field(
        description="Whether that answer could count beside the agents, if the model has not "
        "answered this before and its run gets `documents_of_run`. False once the exchange has "
        "opened or closed since the agents locked"
    )
    others: int = Field(
        description="How many other models alone have locked for this question. The Lab shows each"
    )
    answered: list[str] = Field(
        description="The models that have answered this question alone, in whatever lineup. A "
        "further answer of one of them would take the place after the agents, but could not count",
        examples=[["openrouter:vendor/model"]],
    )


class WhoSaysWhatOut(BaseModel):
    """The first team that locked, and beside it the first model alone. If that one was before the
    team and cannot be compared, the first one after the team takes its place for good. Neither
    what they say nor the result can change which ones that are."""

    question: Question
    made_up: bool = Field(description="Whether only fake agents have answered so far")
    agents: AgentsSayOut
    polymarket: PolymarketSaysOut
    one_model: OneModelSaysOut
    answer: bool | None = Field(description="Null until the forecast can be scored")
    closest: list[Voice] = Field(
        description="After the answer, of those that count. Several if equally close, and none if "
        "there was nobody to compare with"
    )
    text: str = Field(description="One or two sentences on how they differ, or who was closer")


@dataclass(frozen=True, slots=True)
class About:
    """The question as it would be asked now. `asked` is empty if it would not be."""

    question: Question
    asked: Asked | None
    deadline: datetime
    known_on: date
    bells: int | None = None  # As for a forecast, at this moment.


@router.get("/price-questions/{question_id}/who-says-what")
async def compare_price_question(
    question_id: int, session: Session, runner: CurrentRunner
) -> WhoSaysWhatOut:
    working = runner.at_work()  # Asked before anything is read, as for a run.
    await one_moment(session)
    question = await find_question(session, question_id)
    now = await database_clock(session)
    exchange = EXCHANGES[Country(question.company.country)]
    about = About(
        question=Question.CLOSES_ABOVE,
        asked=Asked((question.currency,), question.level),
        deadline=question.lock_before,
        known_on=question.day,
        # Later than this nobody can be asked any more, and the calendar may not reach that far.
        bells=exchange.bells_since(question.last_close_day, min(now, question.closes_at)),
    )
    [shown] = await _show(session, question.id, [about], now, working)
    return shown


@router.get("/events/{event_id}/who-says-what")
async def compare_report(
    event_id: int, session: Session, runner: CurrentRunner
) -> list[WhoSaysWhatOut]:
    """For each question about the report. Without an estimate there is no eps_beat, unless it was
    forecast before the estimate was taken away."""
    working = runner.at_work()
    await one_moment(session)
    event = await find_event(session, event_id)
    now = await database_clock(session)
    known_on = EXCHANGES[Country(event.company.country)].today(event.report_at)
    asked = {
        Question.EPS_BEAT: Asked((event.eps_basis, event.currency), event.eps_estimate)
        if event.eps_estimate is not None
        else None,
        Question.BEATS_INDEX: Asked((event.company.home_index,)),
    }
    abouts = [
        About(question, asked[question], event.report_at, known_on) for question in REPORT_QUESTIONS
    ]
    return await _show(session, event.id, abouts, now, working)


async def _show(
    session: AsyncSession,
    subject_id: int,
    abouts: Sequence[About],
    now: datetime,
    working: Collection[int],
) -> list[WhoSaysWhatOut]:
    prices = await load_market_prices(session, Forecast.event_id == subject_id)
    at_work = await _models_at_work(session, subject_id)
    records_of_all = await _load(session, subject_id)
    shown = []
    for about, records in zip(abouts, records_of_all, strict=False):
        if about.asked is None and not records.forecasts:
            continue
        chosen = choose(records.forecasts)
        beside = chosen.beside_market
        market = prices.get(beside.id) if beside else None
        looking = beside is not None and beside.run_id in working
        said = who_says_what(
            records,
            about.question,
            chosen,
            market,
            looking=looking,
            # A fake one is no answer to real agents.
            model_running=any(not fake or chosen.made_up or not beside for fake in at_work),
            chance=_chance(about, chosen, now),
            known_on=about.known_on,
        )
        shown.append(_as_answer(about.question, said, market, looking))
    return shown


async def _load(session: AsyncSession, subject_id: int) -> list[Records]:
    """Everything about it, and if a team and one model alone have locked, what they read."""
    found = await load_event(session, subject_id)
    forecasts = [forecast for records in found for forecast in records.forecasts]
    if len({forecast.one_model is None for forecast in forecasts}) < 2:
        return found
    runs = {forecast.run_id for forecast in forecasts}
    return await with_readings(session, found, runs)


async def _models_at_work(session: AsyncSession, subject_id: int) -> Sequence[bool]:
    """One for each open run of one model alone: whether it is a fake one."""
    rows = await session.scalars(
        select(LINEUPS.c.made_up)
        .join(Run, Run.lineup_id == LINEUPS.c.lineup_id)
        .where(Run.event_id == subject_id, Run.status == RunStatus.RUNNING)
        .where(LINEUPS.c.one_model.is_not(None))
    )
    return rows.all()


def _chance(about: About, chosen: Chosen, now: datetime) -> Chance:
    if now >= about.deadline:
        return Chance.TOO_LATE
    if chosen.agents is None:
        return Chance.FAIR
    if about.asked != chosen.agents.asked:
        return Chance.CHANGED
    return Chance.FAIR if about.bells == chosen.agents.bells else Chance.LATER


def _as_answer(
    question: Question, said: WhoSaysWhat, market: MarketPrice | None, looking: bool
) -> WhoSaysWhatOut:
    chosen = said.chosen
    alone = chosen.one_model if said.model_status is ModelStatus.LOCKED else None
    has_market = chosen.beside_market and question is not Question.BEATS_INDEX
    return WhoSaysWhatOut(
        question=question,
        made_up=chosen.made_up,
        agents=AgentsSayOut(
            **asdict(said.sayings[Voice.AGENTS]),
            **_which(chosen.agents),
            versions=chosen.agent_versions,
        ),
        polymarket=PolymarketSaysOut(
            **asdict(said.sayings[Voice.POLYMARKET]),
            market=show_market(market, working=looking) if has_market else None,
        ),
        one_model=OneModelSaysOut(
            **asdict(said.sayings[Voice.ONE_MODEL]),
            **_which(alone),
            status=said.model_status,
            model=alone.one_model if alone else None,
            can_ask=said.can_ask,
            would_count=said.would_count,
            others=said.others,
            answered=list(chosen.answered),
        ),
        answer=said.answer,
        closest=list(said.closest),
        text=said.text,
    )


def _which(forecast: LockedForecast | None) -> dict[str, Any]:
    return {
        name: getattr(forecast, name) if forecast else None
        for name in ("run_id", "version", "locked_at")
    }
