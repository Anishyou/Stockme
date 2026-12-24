from collections.abc import Collection
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select

from stockme.api.schemas import EventOut, LineupIn, Plain
from stockme.chat.catalogue import Catalogue
from stockme.chat.desk import Desk
from stockme.chat.estimate import DocumentSize
from stockme.chat.lineup import MOST_AGENTS, Defaults
from stockme.config import Settings
from stockme.db import SessionFactory
from stockme.forecasting.monthly import foresee_refusal
from stockme.models import EarningsEvent
from stockme.providers import Prices, ProviderError, Providers, split_model
from stockme.sources.finnhub_earnings import reported_already

router = APIRouter(tags=["chat"])

LARGEST_ID = 2**31 - 1


class Draft(BaseModel):
    """Send it back with the next message, changed or not. To confirm it, save `lineup` with
    POST /api/lineups and start a run of it with POST /api/events/{event_id}/runs."""

    model_config = ConfigDict(extra="forbid")

    event_id: Annotated[int, Field(ge=1, le=LARGEST_ID)] | None = None
    lineup: LineupIn

    @field_validator("lineup")
    @classmethod
    def not_too_large(cls, lineup: LineupIn) -> LineupIn:
        if len(lineup.agents) > MOST_AGENTS:
            raise ValueError(f"the chat drafts up to {MOST_AGENTS} agents")
        return lineup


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
        examples=["Research SAP with 5 judges"],
    )
    draft: Draft | None = None
    documents: list[DocumentSizeIn] = Field(
        default=[], max_length=100, description="For the estimate. Without them, stored ones count"
    )


class EstimateOut(BaseModel):
    estimated_usd: Plain | None = Field(description="The usual cost. Null if a price is not known")
    at_most_usd: Plain | None = Field(description="The most that it can cost without retries")
    budget_usd: Plain
    warnings: list[str]
    assumptions: list[str]


class ChatOut(BaseModel):
    reply: str
    draft: Draft
    event: EventOut | None = Field(description="The one of the draft, to show it")
    estimate: EstimateOut
    can_start: bool
    reason: str | None = Field(description="Why the draft cannot be started")


def open_desk(settings: Settings, sessions: SessionFactory, providers: Providers) -> Desk:
    """Hands the chat what it may use: a look at the database, and prices."""

    async def ask_prices(model: str) -> Prices:
        provider, name = split_model(model)
        if provider not in providers:
            raise ProviderError(f"no API key is set for {provider}", cost_usd=None)
        return await providers[provider].prices(name)

    catalogue = Catalogue(sessions)

    async def foresee(event: EarningsEvent, models: Collection[str]) -> str | None:
        async with catalogue.reading() as session:
            now = (await session.scalars(select(func.clock_timestamp()))).one()
            if refusal := await reported_already(session, event, now):
                return refusal
            return await foresee_refusal(session, models, settings.run_budget_usd, providers)

    return Desk(
        catalogue,
        ask_prices,
        foresee,
        frozenset(providers),
        Defaults(settings),
        settings.run_budget_usd,
    )


def get_desk(request: Request) -> Desk:
    desk: Desk = request.app.state.desk
    return desk


@router.post("/chat")
async def chat(body: ChatIn, desk: Annotated[Desk, Depends(get_desk)]) -> ChatOut:
    """Turns a message into a draft with an estimate. It stores, starts and spends nothing."""
    answer = await desk.answer(
        body.message,
        body.draft.lineup if body.draft else None,
        body.draft.event_id if body.draft else None,
        [DocumentSize(size.text_bytes, size.title_bytes) for size in body.documents],
    )
    price = answer.estimate
    return ChatOut(
        reply=answer.reply,
        draft=Draft(event_id=answer.event.id if answer.event else None, lineup=answer.lineup),
        event=EventOut.model_validate(answer.event) if answer.event else None,
        estimate=EstimateOut(
            estimated_usd=price.usual_usd,
            at_most_usd=price.at_most_usd,
            budget_usd=price.budget_usd,
            warnings=price.warnings,
            assumptions=price.assumptions,
        ),
        can_start=answer.obstacle is None,
        reason=answer.obstacle,
    )
