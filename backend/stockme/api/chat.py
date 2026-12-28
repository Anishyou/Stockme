from collections.abc import Collection, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Self

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select

from stockme.api.same_reading import sizes_of
from stockme.api.saved_teams import check_saved, show_made_from
from stockme.api.schemas import (
    MADE_FROM,
    DocumentsOfRun,
    EventOut,
    LineupAgentIn,
    LineupIn,
    MadeFromOut,
    Plain,
    SavedLineup,
    reads_one_or_the_other,
)
from stockme.chat.catalogue import Catalogue
from stockme.chat.desk import Desk
from stockme.chat.estimate import DocumentSize, Estimate, Papers
from stockme.chat.lineup import MOST_AGENTS, Defaults
from stockme.chat.topic import About
from stockme.config import Settings
from stockme.db import Session, SessionFactory
from stockme.forecasting.monthly import foresee_refusal, only_free
from stockme.forecasting.obstacles import BlockedBy, Obstacle
from stockme.forecasting.pipeline import reads_earlier_report
from stockme.forecasting.repeats import Counting, CountingWord, find_lineup, foresee_counting
from stockme.lab.made_from import load_made_from
from stockme.models import EarningsEvent, Horizon, Role, SubjectKind
from stockme.providers import Prices, ProviderError, Providers, split_model
from stockme.questions.closes import Closes
from stockme.sources.documents import NothingToRead
from stockme.sources.finnhub_earnings import reported_already

router = APIRouter(tags=["chat"])

LARGEST_ID = 2**31 - 1


class Draft(BaseModel):
    """Send it back with the next message, changed or not. To confirm it, save `lineup` with
    POST /api/lineups and start a run of it with POST /api/events/{event_id}/runs. With a
    `lineup_id` it is saved already, so start a run of that one. Whoever changes the agents has to
    leave the number out."""

    model_config = ConfigDict(extra="forbid")

    event_id: Annotated[int, Field(ge=1, le=LARGEST_ID)] | None = None
    lineup: LineupIn
    lineup_id: SavedLineup = None

    @field_validator("lineup")
    @classmethod
    def not_too_large(cls, lineup: LineupIn) -> LineupIn:
        if len(lineup.agents) > MOST_AGENTS:
            raise ValueError(f"the chat drafts up to {MOST_AGENTS} agents")
        return lineup


class AboutChat(BaseModel):
    """What the draft is about, in the words of a choice. A question about a share needs no
    number, since typing stores nothing."""

    model_config = ConfigDict(extra="forbid")

    kind: SubjectKind = SubjectKind.EARNINGS
    company_id: Annotated[int, Field(ge=1, le=LARGEST_ID)] | None = None
    horizon: Horizon = Field(default=Horizon.WEEK, description="Only counts for a share")


class DocumentSizeIn(BaseModel):
    """As large as the documents of a run can be."""

    model_config = ConfigDict(extra="forbid")

    text_bytes: int = Field(ge=1, le=4_000_000, description="Its text as UTF-8")
    title_bytes: Annotated[int, Field(ge=1, le=1200)] | None = Field(
        default=None, description="Its title as UTF-8. Without it, the longest one is assumed"
    )


class ChatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(
        max_length=2000,
        description="If empty, the draft is only priced again",
        examples=["Research SAP with 5 judges", "SAP in a month with 9 judges"],
    )
    draft: Draft | None = None
    about: AboutChat = Field(
        default=AboutChat(),
        description="What is chosen now. A message that does not say which kind of question it "
        "means keeps this one. The `event_id` of the draft says more, if there is one",
    )
    documents: list[DocumentSizeIn] = Field(
        default=[], max_length=100, description="For the estimate. Without them, stored ones count"
    )
    documents_of_run: DocumentsOfRun | None = None

    @model_validator(mode="after")
    def check_reading(self) -> Self:
        reads_one_or_the_other(self.documents, self.documents_of_run)
        return self


class EstimateOut(BaseModel):
    estimated_usd: Plain | None = Field(description="The usual cost. Null if a price is not known")
    at_most_usd: Plain | None = Field(description="The most that it can cost without retries")
    budget_usd: Plain
    warnings: list[str]
    assumptions: list[str]


class ReadingOut(BaseModel):
    """The stored documents that a run without its own would read now."""

    documents: int = Field(description="All that these agents would read, without the prices")
    with_earlier_report: bool = Field(
        description="Whether one of them is the report before the newest one"
    )
    prices_alone: bool = Field(
        description="Whether the past share prices are all that they would read. Only a question "
        "about a share price can be forecast from them"
    )
    left_out: int = Field(description="Too long for a run beside the others")
    since: datetime = Field(description="Only those published after it count")
    problem: NothingToRead | None = Field(
        description="Why there is nothing to read. A run then needs documents of its own"
    )
    warning: str | None = Field(description="The same as a sentence, as in `estimate.warnings`")


class CountingOut(BaseModel):
    """Whether the run would be scored. Only the first forecast that a lineup locks for a report
    or price question is."""

    word: CountingWord = Field(
        description="first: this run would be the one that counts, said only if it costs money. "
        "partly: one of the two questions about a report is locked already, or another open "
        "run asks it too. running: another run of this lineup is on there. already_locked: all "
        "that it would ask is locked already. time_disputed: the calendar source says that the "
        "report is out, so it would not be scored until the owner decides"
    )
    text: str
    needs_confirmation: bool = Field(
        description="Whether the start needs `confirm_unscored`, because money would be spent "
        "on a run that will not be scored"
    )


class ChatOut(BaseModel):
    reply: str
    changed: str = Field(
        description="The part of the reply about this message: what it changed, or why it was "
        "not understood. Empty if the draft was only priced again"
    )
    draft: Draft
    made_from: MadeFromOut | None = Field(description=MADE_FROM)
    about: AboutChat = Field(description="What the draft is about after the message")
    chosen: bool = Field(
        description="Whether the message itself named the company, the kind of question or how far "
        "ahead, and not only agents"
    )
    event: EventOut | None = Field(description="The one of the draft, to show it")
    estimate: EstimateOut
    reading: ReadingOut | None = Field(
        description="Null if the request has its own documents, or without a company"
    )
    can_start: bool = Field(
        description="False for a share: ask its own estimate, since the chat only knows reports"
    )
    reason: str | None = Field(description="Why the draft cannot be started")
    blocked_by: BlockedBy | None = Field(description="The same as a fixed word")
    counting: CountingOut | None = Field(default=None, description="Null: nothing to say")


def show_counting(counting: Counting | None) -> CountingOut | None:
    if counting is None:
        return None
    return CountingOut(
        word=counting.word, text=counting.text, needs_confirmation=counting.needs_confirmation
    )


def show_estimate(price: Estimate) -> EstimateOut:
    return EstimateOut(
        estimated_usd=price.usual_usd,
        at_most_usd=price.at_most_usd,
        budget_usd=price.budget_usd,
        warnings=price.warnings,
        assumptions=price.assumptions,
    )


def show_reading(papers: Papers, roles: Collection[Role]) -> ReadingOut | None:
    if papers.stored is None:
        return None
    with_earlier = reads_earlier_report(roles)
    earlier = papers.stored.earlier if with_earlier else ()
    return ReadingOut(
        documents=len(papers.stored.taken) + len(earlier),
        with_earlier_report=bool(earlier),
        prices_alone=papers.stored.prices_alone,
        left_out=len(papers.stored.left_out),
        since=papers.stored.since,
        problem=papers.stored.problem,
        warning=papers.warning,
    )


def open_desk(
    settings: Settings, sessions: SessionFactory, providers: Providers, closes: Closes | None
) -> Desk:
    """Hands the chat what it may use: a look at the database, and prices."""

    async def ask_prices(model: str) -> Prices:
        provider, name = split_model(model)
        if provider not in providers:
            raise ProviderError(f"no API key is set for {provider}", cost_usd=None)
        return await providers[provider].prices(name)

    catalogue = Catalogue(sessions, closes)

    async def foresee(event: EarningsEvent, models: Collection[str]) -> Obstacle | None:
        async with catalogue.reading() as session:
            now = (await session.scalars(select(func.clock_timestamp()))).one()
            if refusal := await reported_already(session, event, now):
                return Obstacle(BlockedBy.REPORTED, refusal)
            return await foresee_refusal(session, models, settings.run_budget_usd, providers)

    async def count(
        event: EarningsEvent,
        agents: Sequence[LineupAgentIn],
        lineup: int | None,
        usual_usd: Decimal | None,
    ) -> Counting | None:
        async with catalogue.reading() as session:
            if lineup is None:
                lineup = await find_lineup(session, [(agent.role, agent.model) for agent in agents])
            free = only_free({agent.model for agent in agents}, providers)
            return await foresee_counting(session, event, lineup, free=free, usual_usd=usual_usd)

    return Desk(
        catalogue,
        ask_prices,
        foresee,
        count,
        frozenset(providers),
        Defaults(settings),
        settings.run_budget_usd,
    )


def get_desk(request: Request) -> Desk:
    desk: Desk = request.app.state.desk
    return desk


@router.post("/chat")
async def chat(body: ChatIn, session: Session, desk: Annotated[Desk, Depends(get_desk)]) -> ChatOut:
    """Turns a message into a draft with an estimate. It stores, starts and spends nothing."""
    sizes = [DocumentSize(size.text_bytes, size.title_bytes) for size in body.documents]
    if body.documents_of_run is not None:
        about = body.draft.event_id if body.draft else None
        sizes = await sizes_of(session, body.documents_of_run, about)
    team = None
    if body.draft:
        agents = [(agent.role, agent.model) for agent in body.draft.lineup.agents]
        team = await check_saved(session, body.draft.lineup_id, agents)
    await session.rollback()  # The desk looks for itself, and can take its time.
    answer = await desk.answer(
        body.message,
        body.draft.lineup if body.draft else None,
        body.draft.event_id if body.draft else None,
        sizes,
        About(body.about.kind, body.about.company_id, body.about.horizon),
        of_a_run=body.documents_of_run is not None,
        team=team,
    )
    price = answer.estimate
    made_from = await load_made_from(session, [answer.team.id]) if answer.team else {}
    return ChatOut(
        reply=answer.reply,
        changed=answer.changed,
        draft=Draft(
            event_id=answer.event.id if answer.event else None,
            lineup=answer.lineup,
            lineup_id=answer.team.id if answer.team else None,
        ),
        made_from=show_made_from(made_from.get(answer.team.id)) if answer.team else None,
        about=AboutChat(
            kind=answer.about.kind,
            company_id=answer.about.company_id,
            horizon=answer.about.horizon,
        ),
        chosen=answer.chosen,
        event=EventOut.model_validate(answer.event) if answer.event else None,
        estimate=show_estimate(price),
        reading=show_reading(answer.papers, {agent.role for agent in answer.lineup.agents}),
        can_start=answer.obstacle is None and answer.about.kind is SubjectKind.EARNINGS,
        reason=answer.obstacle.text if answer.obstacle else None,
        blocked_by=answer.obstacle.word if answer.obstacle else None,
        counting=show_counting(answer.counting),
    )
