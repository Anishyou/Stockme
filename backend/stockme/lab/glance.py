"""What a list says about each report or price question: one forecast, and for a price question
also the close and the answer."""

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from stockme.lab.counting import (
    Call,
    LeftOut,
    Scored,
    first_to_lock,
    judge_forecasts,
    reported_event,
)
from stockme.lab.records import (
    KnownResult,
    LockedForecast,
    Records,
    load_forecasts,
    load_price_results,
    load_reports,
)
from stockme.models import Forecast, LineupAgent, PriceQuestion, PriceResult, Question, Run
from stockme.providers import Fake


@dataclass(frozen=True, slots=True)
class ShownForecast:
    """Of several versions the one that locked first, see docs/specs/027-price-list.md. One model
    alone only if no team of agents has locked, see docs/specs/034-comparison.md."""

    forecast: LockedForecast
    made_up: bool  # At least one of its agents is a fake one.
    versions: int  # How many have locked, of the same kind as this one.
    call: Call | None


@dataclass(frozen=True, slots=True)
class ShownAboutReport:
    question: Question
    forecast: LockedForecast
    call: Call | None  # As long as it is not scored, None.


@dataclass(frozen=True, slots=True)
class ShownResult:
    result: PriceResult
    answer: bool | None


@dataclass(frozen=True, slots=True)
class Glance:
    forecast: ShownForecast | None
    result: ShownResult | None


def has_fakes(lineup_id: InstrumentedAttribute[int]) -> ColumnElement[bool]:
    """Whether at least one agent of the lineup makes its answers up."""
    return (
        select(LineupAgent.id)
        .where(LineupAgent.lineup_id == lineup_id)
        .where(LineupAgent.model.startswith(f"{Fake.name}:", autoescape=True))
        .exists()
    )


async def glance_at(session: AsyncSession, question_ids: Collection[int]) -> dict[int, Glance]:
    """In four queries at most, however many questions there are."""
    about = Forecast.event_id.in_(question_ids)
    forecasts = (await load_forecasts(session, about))[Question.CLOSES_ABOVE]
    results = await load_price_results(session, PriceQuestion.id.in_(question_ids))
    fakes = select(Run.id).where(
        Run.id.in_({forecast.run_id for forecast in forecasts}),
        has_fakes(Run.lineup_id),
    )
    made_up = set(await session.scalars(fakes)) if forecasts else set()

    counting = first_to_lock(forecasts)
    records = Records((), forecasts, {i: known for i, (_, known) in results.items()})
    by_question: defaultdict[int, list[tuple[LockedForecast, Scored | LeftOut]]]
    by_question = defaultdict(list)
    for forecast, judged in judge_forecasts(records):  # First locked first.
        if forecast.id in counting and forecast.locked_in_time:
            by_question[forecast.event_id].append((forecast, judged))
    shown = {question_id: _choose(own, made_up) for question_id, own in by_question.items()}
    answers = {
        question_id: ShownResult(result, _answer(known))
        for question_id, (result, known) in results.items()
    }
    return {i: Glance(shown.get(i), answers.get(i)) for i in question_ids}


async def glance_at_reports(
    session: AsyncSession, event_ids: Collection[int]
) -> dict[int, ShownAboutReport]:
    """The forecast that the page of each report shows large: of the team of agents that locked
    first, about the estimate if it was asked about that. In two queries."""
    by_event: defaultdict[int, list[ShownAboutReport]] = defaultdict(list)
    for question, records in (await load_reports(session, event_ids)).items():
        counting = first_to_lock(records.forecasts)
        for forecast, judged in judge_forecasts(records):
            if forecast.id in counting and forecast.locked_in_time:
                call = judged.call if isinstance(judged, Scored) else None
                by_event[forecast.event_id].append(ShownAboutReport(question, forecast, call))
    shown = {}
    for event_id, answers in by_event.items():
        real = [one for one in answers if not one.forecast.made_up] or answers
        agents = [one for one in real if not one.forecast.one_model] or real
        first = min(agents, key=lambda one: (one.forecast.locked_at, one.forecast.id)).forecast
        # Of its two answers, the one about the estimate comes first.
        own_answers = [one for one in agents if one.forecast.version == first.version]
        shown[event_id] = min(own_answers, key=lambda one: one.question is not Question.EPS_BEAT)
    return shown


def _answer(known: KnownResult) -> bool | None:
    event = reported_event(known, known.asked_by_event) if known.asked_by_event else None
    return event.outcome if event else None


def _choose(
    own: Sequence[tuple[LockedForecast, Scored | LeftOut]], made_up: Collection[int]
) -> ShownForecast:
    real = [one for one in own if one[0].run_id not in made_up]
    answered = real or own
    candidates = [one for one in answered if not one[0].one_model] or answered
    forecast, judged = candidates[0]
    return ShownForecast(
        forecast=forecast,
        made_up=not real,
        versions=len(candidates),
        call=judged.call if isinstance(judged, Scored) else None,
    )
