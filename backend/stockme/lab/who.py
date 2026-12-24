"""Who says what about one question: our agents, Polymarket and one model alone.

Pure rules, fixed before any result. They are written down in docs/specs/034-comparison.md.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from stockme.lab.beside import WHY, unequal
from stockme.lab.counting import LeftOut, Scored, answered_before, first_to_lock, judge_forecasts
from stockme.lab.market import NoPrice, price_that_counts, why_no_price
from stockme.lab.records import LockedForecast, Records
from stockme.markets import MarketPrice
from stockme.models import Question


class Voice(StrEnum):
    AGENTS = "agents"
    POLYMARKET = "polymarket"
    ONE_MODEL = "one_model"


NAMES = {
    Voice.AGENTS: "the agents",
    Voice.POLYMARKET: "Polymarket",
    Voice.ONE_MODEL: "one model alone",
}


class ModelStatus(StrEnum):
    LOCKED = "locked"
    RUNNING = "running"
    OTHER_QUESTION = "other_question"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class Chosen:
    """The forecasts that are set beside each other. `made_up` says that only fake agents have
    answered so far, so there was nothing else to choose."""

    agents: LockedForecast | None
    agent_versions: int
    one_model: LockedForecast | None
    # The model that has the place was asked something else than the agents.
    asked_otherwise: bool
    again: bool  # It is not the first answer of this model alone, so it cannot count.
    place_open: bool  # Another model alone could still take the place.
    models: int  # How many versions of one model alone have locked.
    answered: Sequence[str]  # Which models those were, in the order of their first answers.
    late: bool  # A model alone has answered, but only after the deadline.
    made_up: bool

    @property
    def beside_market(self) -> LockedForecast | None:
        """Whose lock was the moment of Polymarket's price."""
        return self.agents or self.one_model


def choose(forecasts: Sequence[LockedForecast]) -> Chosen:
    """All forecasts of one question, in the order in which they were locked.

    Only when they locked, who gave them, what they were asked and what they read can decide,
    never what they say or how it turned out. A dispute about the report time decides nothing here
    either: the owner settles it, and may have seen the numbers by then.
    """
    first = first_to_lock(forecasts)
    counting = [f for f in forecasts if f.id in first and f.locked_in_time]
    real = [f for f in counting if not f.made_up]
    answered = real or counting
    teams = [f for f in answered if not f.one_model]
    alone = [f for f in answered if f.one_model]
    agents = teams[0] if teams else None
    made_up = bool(answered) and not real
    # Repeated ones as well, or somebody could look at many answers before the one that is shown.
    ever = [f for f in forecasts if f.one_model and f.locked_in_time and f.made_up <= made_up]
    placed, place_open = _place(agents, ever)
    otherwise = bool(agents and placed and placed.asked != agents.asked)
    return Chosen(
        agents=agents,
        agent_versions=len(teams),
        one_model=None if otherwise else placed,
        asked_otherwise=otherwise,
        again=placed is not None and placed.id in answered_before(forecasts),
        place_open=place_open,
        models=len(alone),
        answered=list(dict.fromkeys(f.one_model for f in ever if f.one_model)),
        late=any(f.one_model and not f.locked_in_time and f.made_up <= made_up for f in forecasts),
        made_up=made_up,
    )


def _place(
    agents: LockedForecast | None, alone: Sequence[LockedForecast]
) -> tuple[LockedForecast | None, bool]:
    """Who stands beside the agents as one model alone, and whether another one still could.

    Once the number of the agents is known, there is one try only. Otherwise one could ask until a
    model gives the answer that looks best beside theirs.
    """
    if not alone:
        return None, True
    if agents is None or unequal(agents, alone[0], ()) is None:
        return alone[0], False
    locked = (agents.locked_at, agents.id)
    after = next((f for f in alone if (f.locked_at, f.id) > locked), None)
    return after or alone[0], after is None


@dataclass(frozen=True, slots=True)
class Saying:
    """`counts` is whether it takes part in who was closer, and `note` why not, or why it says
    nothing, in whole sentences. `off_by` is in points from the answer, once that is known. They
    are whole, but for a chance near 50%, see `points`."""

    chance: Decimal | None = None
    counts: bool = False
    note: str | None = None
    off_by: Decimal | None = None


@dataclass(frozen=True, slots=True)
class WhoSaysWhat:
    chosen: Chosen
    sayings: Mapping[Voice, Saying]
    model_status: ModelStatus
    can_ask: bool  # One model alone, which would then take the place.
    would_count: bool  # If it reads the same and has not answered this before.
    others: int  # Models alone that have locked as well, and do not have the place.
    answer: bool | None
    closest: Sequence[Voice]
    text: str


NOBODY_YET = "The price is looked up when a forecast locks."
LOOKING = "The price is being looked up. Ask again in a moment."
MODEL_NOTES = {
    ModelStatus.RUNNING: "The model is still at work.",
    ModelStatus.OTHER_QUESTION: "One model alone was asked about another estimate or index than "
    "the agents, so the two cannot be compared.",
    ModelStatus.NONE: "No model has answered this alone.",
}


class Chance(StrEnum):
    """Whether one model alone can still be asked the same as the agents."""

    FAIR = "fair"
    LATER = "later"  # Its answer would be shown, but it could know more than the agents did.
    CHANGED = "changed"
    TOO_LATE = "too_late"


DISPUTED = (
    "It locked after an earlier report time that the source now names, so it does not count until "
    "you decide."
)
ALONE_NOW = "The forecast that it stands beside does not count, so this one does not either."
TOO_LATE_TO_COUNT = "One model has answered this alone, but it locked too late to count."
NOT_AGAIN = "A model that has answered this alone before cannot count any more."
CHANCE_NOTES = {
    Chance.FAIR: "{who} can still be asked. The first answer after the agents keeps this place. It "
    "only counts if it reads the same documents as the agents, and asked from this page it does.",
    Chance.LATER: "{who} can still be asked, but the exchange has opened or closed since the "
    "agents locked. So its answer would keep this place, be shown and not count.",
    Chance.CHANGED: "It can no longer be asked the same, because the estimate or the index has "
    "changed since the agents locked.",
    Chance.TOO_LATE: "Now it is too late to ask.",
}


def who_says_what(
    records: Records,
    question: Question,
    chosen: Chosen,
    market: MarketPrice | None,
    *,
    looking: bool,
    model_running: bool,
    chance: Chance,
    known_on: date,
) -> WhoSaysWhat:
    """`market` is the saved price beside `chosen.beside_market`, and `looking` says that it may
    still come. `known_on` is the day on which the answer will be known."""
    ours, alone, main = chosen.agents, chosen.one_model, chosen.beside_market
    says = {
        Voice.AGENTS: Saying(
            _chance(ours), not ours.time_disputed, DISPUTED if ours.time_disputed else None
        )
        if ours
        else Saying(note="No team of agents has locked a forecast yet."),
        Voice.POLYMARKET: _market(question, main, market, looking),
    }
    status = _status(chosen, model_running)
    is_open = chosen.place_open and status is not ModelStatus.RUNNING
    can_ask = is_open and chance in (Chance.FAIR, Chance.LATER)
    fair = can_ask and chance is Chance.FAIR and not (ours and ours.time_disputed)
    offer = ""
    if status is ModelStatus.NONE:
        offer = CHANCE_NOTES[chance].format(who="It")
    elif can_ask:
        offer = f"{CHANCE_NOTES[chance].format(who='Another model')} {NOT_AGAIN}"
    if alone and status is ModelStatus.LOCKED:
        why = unequal(ours, alone, {alone.id} if chosen.again else ()) if ours else None
        note = f"{WHY[why]}. It does not count." if why else ""
        if not why and alone.time_disputed:
            note = DISPUTED
        says[Voice.ONE_MODEL] = Saying(_chance(alone), not note, _joined(note, offer))
    else:
        is_late = status is ModelStatus.NONE and chosen.late
        told = TOO_LATE_TO_COUNT if is_late else MODEL_NOTES[status]
        says[Voice.ONE_MODEL] = Saying(note=_joined(told, offer))
    if main and main.time_disputed:
        says = {voice: _left_alone(saying) for voice, saying in says.items()}
    has_place = status in (ModelStatus.LOCKED, ModelStatus.OTHER_QUESTION)
    others = chosen.models - has_place

    judged = next((j for f, j in judge_forecasts(records) if main and f.id == main.id), None)
    if isinstance(judged, Scored):
        answer = judged.event.outcome
        says = {voice: _with_distance(saying, answer) for voice, saying in says.items()}
        closest = _closest(says)
        text = _say_closest(says, closest)
        return WhoSaysWhat(chosen, says, status, can_ask, fair, others, answer, closest, text)
    text = _say_difference(says)
    if len(_heard(says)) > 1:
        text = f"{text} {_say_when(judged, known_on)}"
    return WhoSaysWhat(chosen, says, status, can_ask, fair, others, None, [], text)


def _left_alone(saying: Saying) -> Saying:
    return Saying(saying.chance, note=ALONE_NOW) if saying.counts else saying


def _status(chosen: Chosen, model_running: bool) -> ModelStatus:
    if chosen.place_open and model_running:
        return ModelStatus.RUNNING  # Its answer will take the place.
    if chosen.asked_otherwise:
        return ModelStatus.OTHER_QUESTION
    return ModelStatus.LOCKED if chosen.one_model else ModelStatus.NONE


def _joined(*parts: str) -> str | None:
    return " ".join(part for part in parts if part) or None


def _chance(forecast: LockedForecast) -> Decimal:
    return Decimal(f"{forecast.median:.6f}")  # As it is stored.


def _market(
    question: Question, main: LockedForecast | None, market: MarketPrice | None, looking: bool
) -> Saying:
    if question is not Question.BEATS_INDEX:
        if main is None:
            return Saying(note=NOBODY_YET)
        if market is None and looking:
            return Saying(note=LOOKING)
    price = price_that_counts(question, market)
    if isinstance(price, Decimal):
        return Saying(price, True)
    shown = market.price if market and price is NoPrice.THIN else None
    return Saying(shown, note=f"{why_no_price(question, price)}.")


def points(chance: Decimal) -> Decimal:
    """In percent as the pages show it (chanceText in frontend/src/lib/decimal.ts), so that no
    sentence contradicts them. It is whole. Only exactly 50% is 50, because on either side of it
    lies another answer: 49.6% keeps as many digits as it needs to say so."""
    percent = chance * 100
    for digits in range(7):
        near = percent.quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP)
        if near != 50 or percent == 50:
            return near
    return percent


def _with_distance(saying: Saying, answer: bool) -> Saying:
    if saying.chance is None:
        return saying
    off_by = abs(points(saying.chance) - (100 if answer else 0))
    return Saying(saying.chance, saying.counts, saying.note, off_by)


def _heard(says: Mapping[Voice, Saying]) -> list[Voice]:
    return [voice for voice in Voice if says[voice].counts]


def _closest(says: Mapping[Voice, Saying]) -> list[Voice]:
    """Several if they are equally close, nobody without somebody else to compare with."""
    distances = {voice: says[voice].off_by for voice in _heard(says)}
    if len(distances) < 2:
        return []
    least = min(d for d in distances.values() if d is not None)
    return [voice for voice, distance in distances.items() if distance == least]


def _say_closest(says: Mapping[Voice, Saying], closest: Collection[Voice]) -> str:
    others = [voice for voice in _heard(says) if voice not in closest]
    if not closest:
        return "Nobody else gave an answer that counts, so there is nobody to compare with."
    if len(closest) == 1:
        [winner] = closest
        verb = "were" if winner is Voice.AGENTS else "was"
        how = f"closer than {NAMES[others[0]]}" if len(others) == 1 else "closest"
        return _sentence(f"{NAMES[winner]} {verb} {how}")
    if len(closest) == 3:
        return "All three were equally close."
    both = " and ".join(NAMES[voice] for voice in closest)
    than = f", and closer than {NAMES[others[0]]}" if others else ""
    return _sentence(f"{both} were equally close{than}")


def _say_difference(says: Mapping[Voice, Saying]) -> str:
    ours = says[Voice.AGENTS].chance
    if ours is None:
        if says[Voice.ONE_MODEL].chance is None:
            return "Nobody has locked a forecast yet."
        return "Only one model alone has answered so far."
    # The market first, because it is the only one from outside. One that counts goes before one
    # that does not.
    others = [Voice.POLYMARKET, Voice.ONE_MODEL]
    given = [voice for voice in others if says[voice].chance is not None]
    if not given:
        return "There is nobody to compare the agents with yet."
    other = next((voice for voice in given if says[voice].counts), given[0])
    theirs = says[other].chance
    assert theirs is not None  # noqa: S101  (chosen for having one)
    mine, his = points(ours), points(theirs)
    apart = abs(mine - his)
    name = NAMES[other]
    if apart == 0:
        said = f"The agents and {name} say the same."
    elif min(mine, his) >= 50:
        more = "more" if mine > his else "less"
        said = f"The agents are {_points(apart)} {more} confident than {name}."
    else:
        # Below 50%, a lower chance is not less confidence, but more in a no.
        where = "higher" if mine > his else "lower"
        said = f"The agents put the chance {_points(apart)} {where} than {name}."
    if not says[Voice.AGENTS].counts:
        return f"{said} The forecast of the agents does not count."
    return said if says[other].counts else f"{said} That answer does not count."


def _say_when(judged: LeftOut | None, known_on: date) -> str:
    if judged is LeftOut.NOT_REPORTED_YET:
        return f"On {known_on.day} {known_on:%b} we see who was closer."
    if judged is LeftOut.RESULT_MISSING:
        return "The result is not recorded yet."
    if judged is LeftOut.DOES_NOT_MATCH:
        return "The recorded result does not fit this question, so nobody can be called closer."
    return "The forecast is not scored, so nobody can be called closer."


def _points(number: Decimal) -> str:
    return "1 point" if number == 1 else f"{number.normalize():f} points"


def _sentence(text: str) -> str:
    return f"{text[0].upper()}{text[1:]}."
