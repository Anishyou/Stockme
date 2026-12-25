"""What the agent gets to read: what the team knew, how it turned out, and what came later.

Never the price of a prediction market, see docs/specs/040-looking-back.md. The market prices are
not even loaded here.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from stockme.forecasting.plan import Case, Document, PriceCase, case_of
from stockme.lab.counting import Call, Scored
from stockme.looking_back.candidates import AnyResult, Candidate, news_time
from stockme.models import EarningsEvent, Forecast, PriceQuestion, Question, Role, Run, RunAgent
from stockme.models import Vote as StoredVote
from stockme.sources.documents import published_between

# In bytes of UTF-8. The budget reserves one token for each byte. Together with the longest answer
# this fits the default limit of $2.00 for models up to about $8 per million tokens.
ROOM_FOR_CLAIMS = 30_000
ROOM_FOR_REASONS = 20_000
ROOM_FOR_KNOWN = 70_000
ROOM_FOR_LATER = 50_000
MOST_LATER = 40  # More of them would each be too short to say anything.


@dataclass(frozen=True)
class KnownClaim:
    name: str  # Such as C1.
    role: Role
    text: str
    document: Document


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
        Document(name=d.name, title=d.title, url=d.url, published_at=d.published_at, text=d.text)
        for d in sorted(run.documents, key=lambda d: d.id)
    )
    now = (await session.scalars(select(func.clock_timestamp()))).one()
    news = await news_time(session, run.event_id, candidate.question)
    later = await published_between(
        session, news.company_id, forecast.locked_at, min(news.end, now), MOST_LATER
    )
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
        known=shorten_documents(known, ROOM_FOR_KNOWN),
        later=shorten_documents(
            [
                Document(
                    name=f"L{number}",
                    title=d.title,
                    url=d.url,
                    published_at=d.published_at,
                    text=d.text,
                )
                for number, d in enumerate(later, start=1)
            ],
            ROOM_FOR_LATER,
        ),
        day_was_over=news.end <= now,
    )


def _claims(agents: Sequence[RunAgent], known: Sequence[Document]) -> tuple[KnownClaim, ...]:
    documents = {document.name: document for document in known}
    made = [
        (Role(agent.agent.role), claim["text"], documents[claim["document"]])
        for agent in agents
        for claim in agent.claims
    ]
    texts = shorten([text for _, text, _ in made], ROOM_FOR_CLAIMS)
    return tuple(
        KnownClaim(f"C{number}", role, text, document)
        for number, ((role, _, document), text) in enumerate(zip(made, texts, strict=True), start=1)
    )


def _judges(agents: Sequence[RunAgent], votes: Sequence[StoredVote]) -> tuple[JudgeSaid, ...]:
    reasons = {agent.agent_id: agent.reason or "" for agent in agents}
    votes = sorted(votes, key=lambda vote: vote.agent.position)
    texts = shorten([reasons[vote.agent_id] for vote in votes], ROOM_FOR_REASONS)
    return tuple(
        JudgeSaid(vote.agent.position, vote.probability, text)
        for vote, text in zip(votes, texts, strict=True)
    )


def shorten_documents(documents: Sequence[Document], room: int) -> tuple[Document, ...]:
    texts = shorten([document.text for document in documents], room)
    return tuple(
        replace(document, text=text) for document, text in zip(documents, texts, strict=True)
    )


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
