"""Reads what the Lab needs about one question, or a page about one event, in a fixed number
of queries."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Row, String, case, false, func, or_, select, true, type_coerce
from sqlalchemy.dialects.postgresql import JSONB, distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.forecasting.instructions import WHOLE_TEAM
from stockme.lab.made_from import MadeFrom, load_made_from
from stockme.lab.topics import Topic, period_of
from stockme.models import (
    DEADLINE,
    REPORT_QUESTIONS,
    AgentCall,
    Company,
    Country,
    EarningsEvent,
    Forecast,
    Horizon,
    Lineup,
    LineupAgent,
    PriceQuestion,
    PriceResult,
    Question,
    Result,
    Role,
    Run,
    Subject,
    SubjectKind,
    Vote,
)
from stockme.providers import Fake
from stockme.questions.calendar import EXCHANGES
from stockme.questions.closes import Closes, ClosingPrice
from stockme.sources.earlier_reports import (
    Line,
    earlier_report,
    first_sighting,
    newest_line,
    refusal,
)


@dataclass(frozen=True, slots=True)
class Asked:
    """What exactly a forecast was about. Different values are different questions.

    `measure` is the basis and currency of the EPS, the name of the index, or the currency of
    the share price.
    """

    measure: tuple[str, ...]
    estimate: Decimal | None = None  # For closes_above, the level. Empty for beats_index.


@dataclass(frozen=True, slots=True)
class KnownResult:
    """The newest result of one event or price question.

    `value` is the reported EPS, the change of the share price, or the close in shares of the
    day when the level was set. `index_change` is only there for beats_index. `asked_by_event`
    is empty if the event had no estimate. `period` is only there for price questions.
    """

    event_id: int
    country: str
    reported_at: datetime
    measure: tuple[str, ...]
    value: Decimal
    index_change: Decimal | None
    asked_by_event: Asked | None
    period: str | None = None


@dataclass(frozen=True, slots=True)
class LockedForecast:
    id: int
    run_id: int
    event_id: int
    version: str
    lineup_id: int
    asked: Asked
    median: float
    geometric_mean: float
    mean: float
    locked_at: datetime
    locked_in_time: bool
    reported: bool  # The report time has passed, or the day asked about has ended.
    # Locked after an earlier report time that the calendar source names. The owner decides.
    time_disputed: bool = False
    # Only for price questions: how often trading had begun or ended since the last close.
    bells: int | None = None
    one_model: str | None = None  # The model, if its lineup is one judge and nobody else.
    made_up: bool = False  # At least one agent of its lineup is a fake one.
    # A fingerprint of the documents of its run. Only filled in to compare, see reading.py.
    read: str | None = None


@dataclass(frozen=True, slots=True)
class Version:
    """A lineup together with the prompt version of its runs, and what those runs cost."""

    lineup_id: int
    lineup_name: str
    prompt_version: str
    runs: int
    cost_usd: Decimal
    one_model: str | None = None  # As for a forecast.
    made_up: bool = False
    made_from: MadeFrom | None = None  # If it is a new version of a team, with an instruction.

    @property
    def key(self) -> str:
        return version_key(self.lineup_id, self.prompt_version)


@dataclass(frozen=True, slots=True)
class Prices:
    """What the price-only forecast is worked out from."""

    questions: Mapping[int, PriceQuestion]  # Those with a result.
    countries: Mapping[int, Country]  # By company.
    closes: Mapping[int, Mapping[date, ClosingPrice]]  # By company and day.


@dataclass(frozen=True, slots=True)
class Records:
    versions: Sequence[Version]  # Newest first.
    forecasts: Sequence[LockedForecast]  # In the order in which they were locked.
    results: Mapping[int, KnownResult]  # By event.
    prices: Prices | None = None  # Only for price questions, and only if asked for.


@dataclass(frozen=True, slots=True)
class JudgeAnswer:
    forecast_id: int
    model: str
    probability: float
    # Of the calls behind it, or empty if one of them has an unclear cost.
    cost_usd: Decimal | None = None


LEVEL_PLACES = Decimal("0.0001")
# Enough for the sessions whose changes count, see questions/price_only.py.
DAYS_BEFORE = timedelta(days=100)
# Later closes only tell that a jump before the lock was no split, see questions/closes.py.
DAYS_AFTER = timedelta(days=14)


def version_key(lineup_id: int, prompt_version: str) -> str:
    return f"{lineup_id}:{prompt_version}"


RUN_COSTS = (
    select(AgentCall.run_id, func.sum(AgentCall.cost_usd).label("cost_usd"))
    .group_by(AgentCall.run_id)
    .subquery()
)
# One judge reads the documents themselves, because nobody has condensed them. That makes it the
# measure for a team: the same material and no other agent. See docs/specs/034-comparison.md.
# With an instruction of the owner it is no such measure, but a team of one, see spec 045.
LINEUPS = (
    select(
        LineupAgent.lineup_id,
        case(
            (
                (func.count() == 1)
                & func.bool_and(LineupAgent.role == Role.JUDGE)
                & func.bool_and(Lineup.based_on_id.is_(None)),
                func.min(LineupAgent.model),
            )
        ).label("one_model"),
        func.bool_or(LineupAgent.model.startswith(f"{Fake.name}:", autoescape=True)).label(
            "made_up"
        ),
    )
    .join(Lineup, Lineup.id == LineupAgent.lineup_id)
    .group_by(LineupAgent.lineup_id)
    .subquery()
)
# Lineups whose judges are told more than others with the same model. Their answers say nothing
# about the model as it is.
JUDGES_TOLD_MORE = select(Lineup.id).where(
    or_(*(Lineup.instructions.contains([{"agent": whom}]) for whom in (Role.JUDGE, WHOLE_TEAM)))
)
ANSWER_COSTS = (
    select(
        AgentCall.run_id,
        AgentCall.agent_id,
        case(
            (
                func.bool_and(func.coalesce(AgentCall.cost_known, false())),
                func.sum(AgentCall.cost_usd),
            )
        ).label("cost_usd"),
    )
    .group_by(AgentCall.run_id, AgentCall.agent_id)
    .subquery()
)


async def load_records(session: AsyncSession, topic: Topic) -> Records:
    question, about = topic.question, Forecast.question == topic.question
    if topic.kind is SubjectKind.PRICE:
        alike = (PriceQuestion.horizon == topic.horizon) & (PriceQuestion.level_kind == topic.level)
        of_these = Run.event_id.in_(select(PriceQuestion.id).where(alike))
        return Records(
            versions=await _versions(session, of_these),
            forecasts=(await load_forecasts(session, about & alike))[question],
            results=known_only(await load_price_results(session, alike)),
        )
    return Records(
        versions=await _versions(session, Subject.kind == topic.kind),
        forecasts=(await load_forecasts(session, about))[question],
        results=(await _results(session, Result.question == question))[question],
    )


async def with_prices(session: AsyncSession, records: Records, closes: Closes | None) -> Records:
    """Together with what the price-only forecast needs, in two more queries."""
    rows = await session.execute(
        select(PriceQuestion, Company.country)
        .join(Company, Company.id == PriceQuestion.company_id)
        .where(PriceQuestion.id.in_(records.results))
    )
    questions, countries = {}, {}
    for question, country in rows:
        questions[question.id] = question
        countries[question.company_id] = Country(country)
    found: Mapping[int, Mapping[date, ClosingPrice]] = {}
    if closes and questions:
        first = min(question.last_close_day for question in questions.values()) - DAYS_BEFORE
        last = max(question.day for question in questions.values()) + DAYS_AFTER
        found = await closes.closes_between(session, countries, first, last)
    return replace(records, prices=Prices(questions, countries, found))


async def load_event(session: AsyncSession, event_id: int) -> list[Records]:
    """All forecasts and results of one event or price question, for each question about it.
    The versions stay empty."""
    forecasts = await load_forecasts(session, Forecast.event_id == event_id)
    if closes := forecasts[Question.CLOSES_ABOVE]:
        found = await load_price_results(session, PriceQuestion.id == event_id)
        return [Records((), closes, known_only(found))]
    results = await _results(session, Result.event_id == event_id)
    return [Records((), forecasts[question], results[question]) for question in REPORT_QUESTIONS]


async def load_reports(
    session: AsyncSession, event_ids: Collection[int]
) -> dict[Question, Records]:
    """The same about several reports, in two queries. The versions stay empty."""
    forecasts = await load_forecasts(session, Forecast.event_id.in_(event_ids))
    results = await _results(session, Result.event_id.in_(event_ids))
    return {one: Records((), forecasts[one], results[one]) for one in REPORT_QUESTIONS}


async def load_all(session: AsyncSession, subjects: Collection[int]) -> dict[Question, Records]:
    """The same about several, in three queries. The versions stay empty."""
    forecasts = await load_forecasts(session, Forecast.event_id.in_(subjects))
    results = await _results(session, Result.event_id.in_(subjects))
    closes = await load_price_results(session, PriceQuestion.id.in_(subjects))
    results[Question.CLOSES_ABOVE] = known_only(closes)
    return {question: Records((), forecasts[question], results[question]) for question in Question}


async def _versions(session: AsyncSession, chosen: ColumnElement[bool]) -> list[Version]:
    # The version comes from the run, which cannot change, and never from its calls.
    rows = await session.execute(
        select(
            Run.lineup_id,
            Lineup.name,
            type_coerce(Run.prompt_version, String),  # Never empty here, see the filter.
            func.count(),
            func.coalesce(func.sum(RUN_COSTS.c.cost_usd), 0),
            LINEUPS.c.one_model,
            LINEUPS.c.made_up,
            Lineup.based_on_id,
        )
        .join(Lineup, Lineup.id == Run.lineup_id)
        .join(LINEUPS, LINEUPS.c.lineup_id == Run.lineup_id)
        .join(Subject, Subject.id == Run.event_id)
        .outerjoin(RUN_COSTS, RUN_COSTS.c.run_id == Run.id)
        .where(Run.prompt_version.is_not(None), chosen)
        .group_by(
            Run.lineup_id,
            Lineup.name,
            Run.prompt_version,
            LINEUPS.c.one_model,
            LINEUPS.c.made_up,
            Lineup.based_on_id,
        )
        .order_by(func.min(Run.id).desc())
    )
    found = rows.all()
    new = {row.lineup_id for row in found if row.based_on_id is not None}
    made_from = await load_made_from(session, new) if new else {}
    return [Version(*row[:-1], made_from=made_from.get(row.lineup_id)) for row in found]


async def load_forecasts(
    session: AsyncSession, chosen: ColumnElement[bool]
) -> dict[Question, list[LockedForecast]]:
    """In the order in which they were locked."""
    newest, seen = newest_line(), first_sighting()
    query = (
        select(
            Forecast.id,
            Forecast.run_id,
            Forecast.event_id,
            Forecast.question,
            Run.lineup_id,
            Run.prompt_version,
            Forecast.median,
            Forecast.geometric_mean,
            Forecast.mean,
            Forecast.eps_estimate,
            Forecast.eps_basis,
            Forecast.currency,
            Forecast.locked_at,
            # The report time as it stands now, like `locked_in_time` everywhere else.
            (Forecast.locked_at < DEADLINE).label("in_time"),
            (func.coalesce(EarningsEvent.report_at, PriceQuestion.closes_at) <= func.now()).label(
                "reported"
            ),
            PriceQuestion.level,
            PriceQuestion.last_close_day,
            Company.country,
            # Only the statement says which index the judges were asked about. The company
            # may have another home by now.
            case(
                (
                    Forecast.question == Question.BEATS_INDEX,
                    Forecast.statement.cast(JSONB)["index"].astext,
                )
            ).label("index_name"),
            LINEUPS.c.one_model,
            LINEUPS.c.made_up,
            EarningsEvent.report_at,
            EarningsEvent.refused_source_time,
            EarningsEvent.time_decided_at,
            *(column.label(f"newest_{column.name}") for column in newest.c),
            *(column.label(f"seen_{column.name}") for column in seen.c),
        )
        .join(Run, Run.id == Forecast.run_id)
        .join(LINEUPS, LINEUPS.c.lineup_id == Run.lineup_id)
        .outerjoin(EarningsEvent, EarningsEvent.id == Forecast.event_id)
        .outerjoin(PriceQuestion, PriceQuestion.id == Forecast.event_id)
        .outerjoin(
            Company,
            Company.id == func.coalesce(EarningsEvent.company_id, PriceQuestion.company_id),
        )
        .outerjoin(newest, true())
        .outerjoin(seen, true())
        .where(chosen, Run.prompt_version.is_not(None))
        .order_by(Forecast.locked_at, Forecast.id)
    )
    forecasts: dict[Question, list[LockedForecast]] = {question: [] for question in Question}
    for row in await session.execute(query):
        forecasts[Question(row.question)].append(
            LockedForecast(
                id=row.id,
                run_id=row.run_id,
                event_id=row.event_id,
                version=version_key(row.lineup_id, row.prompt_version),
                lineup_id=row.lineup_id,
                asked=_asked(row),
                median=float(row.median),
                geometric_mean=float(row.geometric_mean),
                mean=float(row.mean),
                locked_at=row.locked_at,
                locked_in_time=row.in_time,
                reported=row.reported,
                time_disputed=_is_disputed(row),
                bells=_bells(row),
                one_model=row.one_model,
                made_up=row.made_up,
            )
        )
    return forecasts


def _is_disputed(row: Row[*tuple[Any, ...]]) -> bool:
    newest, seen = _line(row, "newest"), _line(row, "seen")
    if newest is None:
        return False
    refused = refusal(row.refused_source_time, row.time_decided_at)
    earlier = earlier_report(newest, seen, Country(row.country), row.report_at, refused)
    return earlier is not None and earlier.report_at <= row.locked_at


def _line(row: Row[*tuple[Any, ...]], which: str) -> Line | None:
    values = [getattr(row, f"{which}_{field.name}") for field in fields(Line)]
    return None if values[0] is None else Line(*values)


def _bells(row: Row[*tuple[Any, ...]]) -> int | None:
    if row.question != Question.CLOSES_ABOVE:
        return None
    return EXCHANGES[Country(row.country)].bells_since(row.last_close_day, row.locked_at)


def _asked(row: Row[*tuple[Any, ...]]) -> Asked:
    if row.question == Question.EPS_BEAT:
        return Asked((row.eps_basis, row.currency), row.eps_estimate)
    if row.question == Question.CLOSES_ABOVE:
        return Asked((row.currency,), row.level)
    return Asked((row.index_name,))


def known_only(results: Mapping[int, tuple[PriceResult, KnownResult]]) -> dict[int, KnownResult]:
    return {question_id: known for question_id, (_, known) in results.items()}


async def load_price_results(
    session: AsyncSession, chosen: ColumnElement[bool]
) -> dict[int, tuple[PriceResult, KnownResult]]:
    """The newest of each price question, by its id: as it is stored, and for scoring."""
    rows = await session.execute(
        select(PriceResult, PriceQuestion, Company.country)
        .join(PriceQuestion, PriceQuestion.id == PriceResult.question_id)
        .join(Company, Company.id == PriceQuestion.company_id)
        .where(chosen)
        .ext(distinct_on(PriceResult.question_id))
        .order_by(PriceResult.question_id, PriceResult.number.desc())
    )
    return {
        question.id: (result, _known_close(result, question, country))
        for result, question, country in rows
    }


def _known_close(result: PriceResult, question: PriceQuestion, country: str) -> KnownResult:
    return KnownResult(
        event_id=question.id,
        country=country,
        reported_at=question.closes_at,
        measure=(result.currency,),
        # Two shares of today that were one when the level was set count together.
        # As exact as a level: a third or a seventh of a share cannot be written down.
        value=(result.close * result.shares).quantize(LEVEL_PLACES),
        index_change=None,
        asked_by_event=Asked((question.currency,), question.level),
        period=period_of(Horizon(question.horizon), question.closes_at.astimezone(UTC)),
    )


async def _results(
    session: AsyncSession, chosen: ColumnElement[bool]
) -> dict[Question, dict[int, KnownResult]]:
    """The newest of each event, by its id."""
    rows = await session.execute(
        select(Result, EarningsEvent.report_at, Company.country)
        .join(EarningsEvent, EarningsEvent.id == Result.event_id)
        .join(Company, Company.id == EarningsEvent.company_id)
        .where(chosen)
        .ext(distinct_on(Result.event_id, Result.question))
        .order_by(Result.event_id, Result.question, Result.number.desc())
    )
    results: dict[Question, dict[int, KnownResult]] = {question: {} for question in Question}
    for result, report_at, country in rows:
        known = _known(result, country, report_at)
        results[Question(result.question)][result.event_id] = known
    return results


def _known(result: Result, country: str, report_at: datetime) -> KnownResult:
    # The database makes sure that the facts of each question are complete.
    asked: Asked | None
    measure: tuple[str, ...]
    if result.question == Question.EPS_BEAT:
        measure = (str(result.eps_basis), str(result.currency))
        value = result.reported_eps
        asked = None
        if result.event_eps_estimate is not None:
            asked = Asked(
                (str(result.event_eps_basis), str(result.event_currency)),
                result.event_eps_estimate,
            )
    else:
        measure = (str(result.index_name),)
        value = result.share_change_pct
        asked = Asked(measure)
    if value is None:
        raise ValueError(f"Result {result.id} has no facts")
    return KnownResult(
        event_id=result.event_id,
        country=country,
        reported_at=report_at,
        measure=measure,
        value=value,
        index_change=result.index_change_pct,
        asked_by_event=asked,
    )


async def load_answers(
    session: AsyncSession, question: Question, lineup_id: int | None
) -> list[JudgeAnswer]:
    """What each judge said, by its position in the panel. Over all lineups, those that got an
    instruction are left out: the first answer of a model counts, and it could be one of theirs."""
    query = (
        select(Vote.forecast_id, LineupAgent.model, Vote.probability, ANSWER_COSTS.c.cost_usd)
        .join(Forecast, Forecast.id == Vote.forecast_id)
        .join(LineupAgent, LineupAgent.id == Vote.agent_id)
        .outerjoin(
            ANSWER_COSTS,
            (ANSWER_COSTS.c.run_id == Forecast.run_id) & (ANSWER_COSTS.c.agent_id == Vote.agent_id),
        )
        .where(Forecast.question == question)
        .order_by(Vote.forecast_id, LineupAgent.position)
    )
    if lineup_id is None:
        query = query.where(LineupAgent.lineup_id.not_in(JUDGES_TOLD_MORE))
    else:
        query = query.where(LineupAgent.lineup_id == lineup_id)
    return [
        JudgeAnswer(forecast_id, model, float(probability), cost_usd)
        for forecast_id, model, probability, cost_usd in await session.execute(query)
    ]
