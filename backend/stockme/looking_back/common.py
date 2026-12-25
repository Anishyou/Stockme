"""What the wrong calls have in common. Plain code counts, no model does."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.lab.counting import Call, Scored
from stockme.looking_back.candidates import Candidate, find_candidates
from stockme.looking_back.shown import choose_shown, is_made_up, load_look_backs
from stockme.models import Cause, DecidedIdea, Forecast, IdeaDecision, LookBack

# With fewer, a cause that is named twice looks like a pattern and is none.
ENOUGH = 5


@dataclass(frozen=True, slots=True)
class WrongCall:
    candidate: Candidate
    look_back: LookBack
    decision: IdeaDecision


@dataclass(slots=True)
class InCommon:
    """Of real or of fake agents, never of both."""

    calls: int = 0
    causes: dict[Cause, list[WrongCall]] = field(default_factory=dict)  # The most named first.
    # In no count: their answers were replaced, but the owner has decided on their ideas.
    kept: Sequence[WrongCall] = ()

    @property
    def is_enough(self) -> bool:
        return self.calls >= ENOUGH


async def find_in_common(session: AsyncSession) -> tuple[InCommon, InCommon]:
    """Real ones and made-up ones. The session has to look at one moment."""
    look_backs = await load_look_backs(session)
    subjects = set(
        await session.scalars(select(Forecast.event_id).where(Forecast.id.in_(look_backs)))
    )
    candidates = await find_candidates(session, subjects)
    decisions = await load_decisions(session)
    wrong = [
        WrongCall(candidate, shown, decisions.get(shown.id, IdeaDecision.UNDECIDED))
        for own in candidates.values()
        for candidate in own
        if (shown := _of_wrong_call(candidate, look_backs.get(candidate.forecast.id, [])))
    ]

    counted = {one.look_back.id for one in wrong}
    kept = [
        WrongCall(candidate, one, decisions[one.id])
        for own in candidates.values()
        for candidate in own
        for one in look_backs.get(candidate.forecast.id, [])
        if one.id not in counted
        and decisions.get(one.id, IdeaDecision.UNDECIDED) is not IdeaDecision.UNDECIDED
    ]

    def by_fakes(one: WrongCall) -> bool:
        return one.candidate.forecast.made_up or is_made_up(one.look_back)

    return (
        _count(
            [one for one in wrong if not by_fakes(one)], [one for one in kept if not by_fakes(one)]
        ),
        _count([one for one in wrong if by_fakes(one)], [one for one in kept if by_fakes(one)]),
    )


async def load_decisions(session: AsyncSession) -> Mapping[int, IdeaDecision]:
    rows = await session.execute(
        select(DecidedIdea.look_back_id, DecidedIdea.decision)
        .ext(distinct_on(DecidedIdea.look_back_id))
        .order_by(DecidedIdea.look_back_id, DecidedIdea.id.desc())
    )
    return {look_back_id: IdeaDecision(decision) for look_back_id, decision in rows}


def _of_wrong_call(candidate: Candidate, look_backs: Sequence[LookBack]) -> LookBack | None:
    """The one that counts, if the forecast still does and was wrong."""
    if not isinstance(candidate.judged, Scored) or candidate.judged.call is not Call.WRONG:
        return None
    return choose_shown(look_backs, candidate.result).newest


def _count(wrong: Sequence[WrongCall], kept: Sequence[WrongCall]) -> InCommon:
    causes: dict[Cause, list[WrongCall]] = {}
    for one in sorted(wrong, key=lambda one: -one.look_back.id):
        # A finished one always has a cause, which the database makes sure of.
        causes.setdefault(Cause(one.look_back.cause or ""), []).append(one)
    order = list(Cause)
    ranked = sorted(causes.items(), key=lambda own: (-len(own[1]), order.index(own[0])))
    return InCommon(len(wrong), dict(ranked), sorted(kept, key=lambda one: -one.look_back.id))
