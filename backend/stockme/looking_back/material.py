"""What the agent gets to read: what the team knew, how it turned out, and what came later.

Never the price of a prediction market, see docs/specs/040-looking-back.md. The market prices are
not even loaded here.
"""

from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from stockme.forecasting.plan import Case, Change, Document, Passage, PriceCase, case_of
from stockme.lab.counting import Call, Scored
from stockme.looking_back.candidates import AnyResult, Candidate, news_time
from stockme.models import (
    ChangeKind,
    Direction,
    EarningsEvent,
    Forecast,
    PriceQuestion,
    Question,
    ReportMark,
    Role,
    Run,
    RunAgent,
)
from stockme.models import Vote as StoredVote
from stockme.sources.documents import published_between

# In bytes of UTF-8. The budget reserves one token for each byte. Together with the longest answer
# this fits the default limit of $2.00 for models up to about $8 per million tokens.
ROOM_FOR_CLAIMS = 30_000
ROOM_FOR_REASONS = 20_000
ROOM_FOR_KNOWN = 70_000
ROOM_FOR_LATER = 50_000
# A company's own statement can be longer than all of this. It tells more than any article, so many
# short ones must not take its place. Of the report before the newest one less is enough, because
# what the team found in it stands with the claims.
LEAST_FOR_EARLIER = 10_000
LEAST_FOR_NEWEST = 25_000
LEAST_FOR_OWN = 25_000
MOST_LATER = 40  # More of them would each be too short to say anything.


@dataclass(frozen=True)
class KnownClaim:
    name: str  # Such as C1.
    role: Role
    text: str
    document: Document
    # With the two passages that plain code has found in the reports.
    change: Change | None = None


@dataclass(frozen=True)
class JudgeSaid:
    position: int
    chance: Decimal
    reason: str


@dataclass(frozen=True)
class Material:
    question: Question
    case: Case | PriceCase
    chance: Decimal
    locked_at: datetime
    call: Call
    answer: bool
    result: AnyResult
    roles: tuple[Role, ...]  # Those of the team, each once.
    claims: tuple[KnownClaim, ...]
    judges: tuple[JudgeSaid, ...]
    known: tuple[Document, ...]
    later: tuple[Document, ...]
    day_was_over: bool

    @property
    def names(self) -> tuple[str, ...]:
        """What a point can rest on."""
        documents = (*self.known, *self.later)
        return (*(claim.name for claim in self.claims), *(d.name for d in documents))


async def gather(session: AsyncSession, candidate: Candidate, scored: Scored) -> Material:
    if candidate.result is None:
        raise ValueError(f"Forecast {candidate.forecast.id} is scored without a result")
    forecast = await session.get_one(
        Forecast,
        candidate.forecast.id,
        options=[selectinload(Forecast.votes).joinedload(StoredVote.agent)],
    )
    run = await session.get_one(
        Run,
        forecast.run_id,
        options=[
            joinedload(Run.event).joinedload(EarningsEvent.company),
            joinedload(Run.price_question).joinedload(PriceQuestion.company),
            selectinload(Run.documents),
            selectinload(Run.agents).joinedload(RunAgent.agent),
        ],
    )
    known = tuple(
        Document(
            name=d.name,
            title=d.title,
            url=d.url,
            published_at=d.published_at,
            text=d.text,
            report=ReportMark(d.report) if d.report else None,
        )
        for d in sorted(run.documents, key=lambda d: d.id)
    )
    now = (await session.scalars(select(func.clock_timestamp()))).one()
    news = await news_time(session, run.event_id, candidate.question)
    later = await published_between(
        session, news.company_id, forecast.locked_at, min(news.end, now), MOST_LATER
    )
    named = {f"L{number}": found for number, found in enumerate(later, start=1)}
    agents = sorted(run.agents, key=lambda agent: agent.agent.position)
    return Material(
        question=candidate.question,
        case=case_of(run),
        chance=forecast.median,
        locked_at=forecast.locked_at,
        call=scored.call,
        answer=scored.event.outcome,
        result=candidate.result,
        roles=tuple(dict.fromkeys(Role(agent.agent.role) for agent in agents)),
        claims=_claims(agents, known),
        judges=_judges(agents, forecast.votes),
        known=shorten_documents(
            known,
            ROOM_FOR_KNOWN,
            [
                (_marked(known, ReportMark.NEWEST), LEAST_FOR_NEWEST),
                (_marked(known, ReportMark.EARLIER), LEAST_FOR_EARLIER),
            ],
        ),
        later=shorten_documents(
            [
                Document(
                    name=name,
                    title=d.title,
                    url=d.url,
                    published_at=d.published_at,
                    text=d.text,
                )
                for name, (d, _) in named.items()
            ],
            ROOM_FOR_LATER,
            [({name for name, (_, is_own) in named.items() if is_own}, LEAST_FOR_OWN)],
        ),
        day_was_over=news.end <= now,
    )


def _claims(agents: Sequence[RunAgent], known: Sequence[Document]) -> tuple[KnownClaim, ...]:
    documents = {document.name: document for document in known}
    made = [(Role(agent.agent.role), claim) for agent in agents for claim in agent.claims]
    said = [
        KnownClaim(
            f"C{number}",
            role,
            claim["text"],
            documents[claim["document"]],
            _read_change(claim.get("change")),
        )
        for number, (role, claim) in enumerate(made, start=1)
    ]
    # The passages share the room with the claims.
    texts = iter(shorten([text for claim in said for text in _texts(claim)], ROOM_FOR_CLAIMS))
    return tuple(_with_texts(claim, texts) for claim in said)


def _read_change(stored: Mapping[str, Any] | None) -> Change | None:
    """As as_stored() in forecasting/changes.py has written it."""
    if stored is None:
        return None
    before, after = (
        Passage(passage["text"], passage["document"]) if (passage := stored[name]) else None
        for name in ("before", "after")
    )
    return Change(ChangeKind(stored["kind"]), Direction(stored["direction"]), before, after)


def _texts(claim: KnownClaim) -> list[str]:
    change = claim.change
    passages = (change.before, change.after) if change else ()
    return [claim.text, *(passage.text for passage in passages if passage)]


def _with_texts(claim: KnownClaim, texts: Iterator[str]) -> KnownClaim:
    """With the next ones, in the order of _texts()."""
    text = next(texts)
    if claim.change is None:
        return replace(claim, text=text)
    before, after = (
        passage and replace(passage, text=next(texts))
        for passage in (claim.change.before, claim.change.after)
    )
    return replace(claim, text=text, change=replace(claim.change, before=before, after=after))


def _judges(agents: Sequence[RunAgent], votes: Sequence[StoredVote]) -> tuple[JudgeSaid, ...]:
    reasons = {agent.agent_id: agent.reason or "" for agent in agents}
    votes = sorted(votes, key=lambda vote: vote.agent.position)
    texts = shorten([reasons[vote.agent_id] for vote in votes], ROOM_FOR_REASONS)
    return tuple(
        JudgeSaid(vote.agent.position, vote.probability, text)
        for vote, text in zip(votes, texts, strict=True)
    )


def _marked(documents: Sequence[Document], mark: ReportMark) -> set[str]:
    return {document.name for document in documents if document.report is mark}


def shorten_documents(
    documents: Sequence[Document], room: int, apart: Sequence[tuple[Collection[str], int]]
) -> tuple[Document, ...]:
    """Each group in `apart` has its least of the room for sure. All others are served first, and
    then the groups in their order, each with what is left."""
    named = {name for names, _ in apart for name in names}
    groups = [([d for d in documents if d.name not in named], 0)]
    groups += [([d for d in documents if d.name in names], least) for names, least in apart]
    kept = [min(least, _size(group)) for group, least in groups]
    texts: dict[str, str] = {}
    for number, (group, _) in enumerate(groups):
        most = room - sum(kept[number + 1 :])
        cut = shorten([d.text for d in group], most)
        texts |= zip((d.name for d in group), cut, strict=True)
        room -= min(_size(group), most)
    return tuple(replace(document, text=texts[document.name]) for document in documents)


def _size(documents: Sequence[Document]) -> int:
    return sum(len(document.text.encode()) for document in documents)


def shorten(texts: Sequence[str], room: int) -> list[str]:
    """Cut so that all fit together. Short ones stay whole, and the long ones share what is left."""
    encoded = [text.encode() for text in texts]
    cut: dict[int, str] = {}
    for done, place in enumerate(sorted(range(len(texts)), key=lambda n: len(encoded[n]))):
        most = room // (len(texts) - done)
        whole = len(encoded[place]) <= most
        cut[place] = (
            texts[place]
            if whole
            else f"{encoded[place][:most].decode(errors='ignore')}\n[The rest is left out here.]"
        )
        room -= min(len(encoded[place]), most)
    return [cut[place] for place in range(len(texts))]
