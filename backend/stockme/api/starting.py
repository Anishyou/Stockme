"""How a run starts, whoever starts it: a press or the switch of docs/specs/044. What is checked
here holds for both. It raises CannotStart, which the API sends as a refusal."""

from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from stockme.api.same_reading import documents_of
from stockme.api.schemas import DocumentIn, LeftOutBecause, LeftOutDocument, RunIn
from stockme.chat.estimate import AskPrices, DocumentSize, Estimate, estimate, named_papers
from stockme.chat.phrases import CENT, exact
from stockme.db import database_clock
from stockme.forecasting.calls import ANSWERS
from stockme.forecasting.instructions import read_instructions
from stockme.forecasting.monthly import only_free, take_turn
from stockme.forecasting.obstacles import BlockedBy, CannotStart
from stockme.forecasting.pipeline import reads_earlier_report
from stockme.forecasting.price_prompts import PRICE_PROMPT_VERSION
from stockme.forecasting.prompts import PROMPT_VERSION
from stockme.forecasting.repeats import foresee_counting
from stockme.forecasting.runner import Runner
from stockme.looking_back.desk import in_cents
from stockme.models import (
    AgentState,
    EarningsEvent,
    Lineup,
    PriceQuestion,
    ReportMark,
    Role,
    Run,
    RunAgent,
    RunDocument,
    RunStatus,
)
from stockme.providers import split_model
from stockme.questions.asking import TOO_LATE
from stockme.sources.documents import Stored, StoredText, choose_documents, load_documents
from stockme.sources.finnhub_earnings import reported_already
from stockme.sources.own_reports import BY_HAND, NOT_READ_BY_THEM
from stockme.sources.price_history import PastPrices, price_history

Readable = DocumentIn | StoredText | PastPrices | RunDocument


@dataclass(frozen=True)
class Reading:
    """What a run gets to read."""

    documents: Sequence[tuple[Readable, ReportMark | None]]
    nothing_to_compare: str | None  # Why no two of them are reports to compare.
    left_out: list[LeftOutDocument] = field(default_factory=list)

    @classmethod
    def of_run(cls, copied: Sequence[RunDocument]) -> "Reading":
        documents = [(d, ReportMark(d.report) if d.report else None) for d in copied]
        found = any(report for _, report in documents)
        return cls(documents, None if found else NOT_READ_BY_THEM)


@dataclass(frozen=True)
class Starter:
    """What every start needs besides the request."""

    runner: Runner
    ask_prices: AskPrices
    run_budget_usd: Decimal  # RUN_BUDGET_USD, the most that any run may spend.


def highest(price: Estimate, starter: Starter) -> Decimal | None:
    """The most that one run can cost, as the owner of a switch agrees to it. No run can go beyond
    RUN_BUDGET_USD, and none starts without any money, although some models of a paid provider
    cost nothing."""
    if price.at_most_usd is None:
        return None
    return max(in_cents(min(price.at_most_usd, starter.run_budget_usd)), CENT)


@dataclass(frozen=True)
class NoPress:
    """For a run that starts by itself."""

    # Looks once more, when it is its turn and what the run can cost is known (None: it is free).
    # It raises CannotStart.
    last_look: Callable[[Run, Estimate | None], Awaitable[None]]
    # Takes no more from the month than each agent needs to answer twice, if less than the budget.
    own_cost_only: bool = False


async def start_on_report(
    session: AsyncSession,
    event_id: int,
    body: RunIn,
    starter: Starter,
    no_press: NoPress | None = None,
) -> int:
    """Returns the number of the run, which is at work by then."""
    event = await session.get(EarningsEvent, event_id, options=[joinedload(EarningsEvent.company)])
    if event is None:
        raise CannotStart(404, "No event with this id")
    ready = await _check(session, body, starter)

    # The database's clock also decides whether a forecast is in time.
    now = await database_clock(session)
    if event.report_at <= now:
        raise CannotStart(409, "The report time has passed, so this can no longer be forecast")
    if refusal := await reported_already(session, event, now):
        raise CannotStart(409, refusal, BlockedBy.REPORTED)
    run = Run(
        event_id=event.id,
        prompt_version=PROMPT_VERSION,
        eps_estimate=event.eps_estimate,
        eps_basis=event.eps_basis,
        currency=event.currency,
        started_at=now,
    )
    return await _begin(session, run, body, ready, event, starter, no_press)


async def start_on_price(
    session: AsyncSession,
    question: PriceQuestion,
    body: RunIn,
    starter: Starter,
    no_press: NoPress | None = None,
) -> int:
    """The same for a question about the share price. It needs its company."""
    ready = await _check(session, body, starter)
    now = await database_clock(session)
    if question.lock_before <= now:
        raise CannotStart(409, TOO_LATE)
    run = Run(
        event_id=question.id,
        prompt_version=PRICE_PROMPT_VERSION,
        currency=question.currency,
        started_at=now,
    )
    return await _begin(session, run, body, ready, question, starter, no_press)


@dataclass(frozen=True)
class Ready:
    """A request whose lineup and budget are in order."""

    lineup: Lineup
    budget: Decimal
    own_budget: bool  # Lower than RUN_BUDGET_USD, as the request wants it.


async def _check(session: AsyncSession, body: RunIn, starter: Starter) -> Ready:
    lineup = await session.get(Lineup, body.lineup_id, options=[selectinload(Lineup.agents)])
    if lineup is None:
        raise CannotStart(404, "No team with this id")
    budget = starter.run_budget_usd if body.budget_usd is None else body.budget_usd
    if budget > starter.run_budget_usd:
        raise CannotStart(
            422,
            f"A run may spend at most {exact(starter.run_budget_usd)}, the limit per run in the "
            "settings",
        )
    needed = {split_model(agent.model)[0] for agent in lineup.agents}
    if missing := sorted(needed - starter.runner.tools.providers.keys()):
        raise CannotStart(409, f"No API key is set for: {', '.join(missing)}", BlockedBy.NO_KEY)
    return Ready(lineup, budget, own_budget=budget < starter.run_budget_usd)


async def _begin(
    session: AsyncSession,
    run: Run,
    body: RunIn,
    ready: Ready,
    subject: EarningsEvent | PriceQuestion,
    starter: Starter,
    no_press: NoPress | None,
) -> int:
    """The same for every kind of question: documents, whether the money would be well spent, the
    monthly budget, and off it goes. `run` says which prompts its agents get."""
    roles = {Role(agent.role) for agent in ready.lineup.agents}
    if body.documents_of_run is not None:
        reading = Reading.of_run(await documents_of(session, body.documents_of_run, subject.id))
    else:
        reading = await _gather_documents(
            session,
            body.documents,
            subject.company_id,
            run.started_at,
            roles,
            prices_can_do=isinstance(subject, PriceQuestion),
        )
    models = {agent.model for agent in ready.lineup.agents}
    providers = starter.runner.tools.providers
    # Worked out before it is this start's turn, because a price list can be slow.
    price = None
    if not only_free(models, providers):
        price = await foresee_cost(ready, subject, reading, starter.ask_prices)
    budget = ready.budget
    if no_press and no_press.own_cost_only and price and (most := highest(price, starter)):
        budget = min(budget, ANSWERS * most)
    if obstacle := await take_turn(session, models, budget, providers):
        raise CannotStart(409, obstacle.text, obstacle.word)
    run.lineup_id = ready.lineup.id
    if no_press:
        await no_press.last_look(run, price)
    if price is not None:
        await _refuse_waste(session, body, subject, price)
    run.by_itself = no_press is not None
    run.status = RunStatus.RUNNING
    run.budget_usd = budget
    run.documents = [
        RunDocument(
            name=f"D{number}",
            title=document.title,
            url=str(document.url),
            published_at=document.published_at,
            text=document.text,
            report=report,
        )
        for number, (document, report) in enumerate(reading.documents, start=1)
    ]
    run.left_out = [document.model_dump(mode="json") for document in reading.left_out]
    run.agents = [
        RunAgent(
            agent_id=agent.id,
            state=AgentState.WAITING,
            reason=reading.nothing_to_compare if agent.role == Role.CHANGES else None,
        )
        for agent in ready.lineup.agents
    ]
    session.add(run)
    await session.commit()
    starter.runner.start(run.id)
    return run.id


async def foresee_cost(
    ready: Ready,
    subject: EarningsEvent | PriceQuestion,
    reading: Reading,
    ask_prices: AskPrices,
) -> Estimate:
    sizes = [
        DocumentSize.of(document.text, document.title, str(document.url), report)
        for document, report in reading.documents
    ]
    agents = Counter((Role(agent.role), agent.model) for agent in ready.lineup.agents)
    return await estimate(
        agents,
        subject,
        named_papers(sizes, nothing_to_compare=reading.nothing_to_compare),
        ask_prices,
        ready.budget,
        own_budget=ready.own_budget,
        instructions=read_instructions(ready.lineup.instructions),
    )


async def _refuse_waste(
    session: AsyncSession, body: RunIn, subject: EarningsEvent | PriceQuestion, price: Estimate
) -> None:
    """Stops a start that would most likely spend its money for nothing. It has to be this
    start's turn, so that no other run of the same lineup begins meanwhile."""
    if price.refused:
        raise CannotStart(409, price.refused, BlockedBy.NO_PRICE)
    if price.too_dear:
        raise CannotStart(409, price.too_dear, BlockedBy.OVER_RUN_BUDGET)
    if body.confirm_unscored:
        return
    counting = await foresee_counting(
        session, subject, body.lineup_id, free=False, usual_usd=price.usual_usd
    )
    if counting and counting.needs_confirmation:
        raise CannotStart(409, f"{counting.text} To start it all the same, send confirm_unscored")


def _left_out(document: Stored, because: LeftOutBecause) -> LeftOutDocument:
    return LeftOutDocument(
        title=document.title,
        url=document.url,
        published_at=document.published_at,
        because=because,
    )


async def _gather_documents(
    session: AsyncSession,
    given: list[DocumentIn] | None,
    company_id: int,
    now: datetime,
    roles: Collection[Role],
    *,
    prices_can_do: bool,
) -> Reading:
    """Those of the request, or else the stored ones, with those that did not fit. Both with how
    the share price moved, so that all runs know the same about it."""
    if given is not None:
        late = [str(n) for n, d in enumerate(given, start=1) if d.published_at > now]
        if late:
            raise CannotStart(
                422,
                "Agents must not see the future. Dated after the start of this run: "
                f"document {', '.join(late)}",
            )
        history = await price_history(session, company_id, now)
        read: list[Readable] = [*given, *([history] if history else [])]
        return Reading([(document, None) for document in read], BY_HAND)

    choice = await choose_documents(session, company_id, now, prices_can_do=prices_can_do)
    if refusal := choice.refusal:
        raise CannotStart(409, refusal, choice.problem)
    with_earlier = reads_earlier_report(roles)
    documents = await load_documents(session, choice, with_earlier=with_earlier)
    too_long = [_left_out(one, LeftOutBecause.TOO_LONG) for one in choice.left_out]
    not_theirs = [
        _left_out(one, LeftOutBecause.EARLIER_REPORT)
        for one in choice.earlier
        # Nobody expects an older one.
        if not with_earlier and one.published_at > choice.since
    ]
    left_out = [*not_theirs, *too_long]
    return Reading(documents, choice.nothing_to_compare, left_out)
