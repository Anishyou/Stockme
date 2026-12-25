import asyncio
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, ClassVar, Protocol

from sqlalchemy import func, select, update

from stockme.db import SessionFactory
from stockme.forecasting.answers import BadAnswer, storable
from stockme.forecasting.budget import Budget, usd
from stockme.forecasting.plan import Agent, RunStopped
from stockme.models import (
    DEADLINE,
    AgentCall,
    AgentState,
    EarningsEvent,
    PriceQuestion,
    Run,
    RunAgent,
    RunStatus,
)
from stockme.providers import Prompt, Provider, ProviderError, Providers, split_model

ANSWERS = 2  # An answer that is not valid is asked for once more.
LONGEST_WAIT = 60.0
TOO_LATE = "The report time passed before the forecast could be locked"
TOO_LATE_FOR_PRICE = "The deadline of this question passed before the forecast could be locked"


async def finish[T](work: Coroutine[Any, Any, T]) -> T:
    """Lets a write run to its end even if this task is cancelled meanwhile."""
    task = asyncio.ensure_future(work)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.wait([task])
        raise


@dataclass(frozen=True)
class Tools:
    """What all runs and look backs of this process share."""

    sessions: SessionFactory
    providers: Providers
    slots: asyncio.Semaphore
    time_limit: float = 180.0
    # A failed request is repeated after each of these, or after the wait that the
    # provider names. So there are three attempts for one answer.
    pauses: tuple[float, ...] = (1.0, 4.0)


class Answerer(Protocol):
    """Whoever is asked. Its text names it in what is stored and shown."""

    @property
    def model(self) -> str: ...


class PaidCalls[Who: Answerer](ABC):
    """Sends requests and accounts for their money, whatever they are for. Nothing else may
    ask a model: each call is written down before it is sent and settled after it.

    No database session is open while a model works, since that can take minutes
    and there are fewer connections than calls.
    """

    # What a call says for itself if it is cut off.
    CUT_OFF: ClassVar[str]

    def __init__(self, tools: Tools, budget: Budget) -> None:
        self.tools = tools
        self.budget = budget

    @abstractmethod
    async def _open(self, agent: Who, reserved: Decimal) -> int:
        """Records the call before it is sent, or raises RunStopped if nobody needs it any more."""

    @abstractmethod
    async def _close(self, call_id: int, **results: Any) -> None:
        """Records what came of it."""

    @abstractmethod
    async def _give_up(self, agent: Who) -> None:
        """No more calls for this agent, which has no answer."""

    async def ask[T](self, agent: Who, prompt: Prompt, read: Callable[[str], T]) -> T:
        for _ in range(ANSWERS):
            text = await self._answer(agent, prompt)
            try:
                return read(text)
            except BadAnswer:
                continue
        await self._give_up(agent)
        raise RunStopped(f"{agent} gave {ANSWERS} answers that do not fit what was asked for")

    async def _answer(self, agent: Who, prompt: Prompt) -> str:
        provider_name, model = split_model(agent.model)
        provider = self.tools.providers[provider_name]
        # The slot is kept while waiting to try again: a provider that asks for
        # a break should not get another call in its place.
        async with self.tools.slots:
            pauses = iter(self.tools.pauses)
            while True:
                try:
                    return await self._attempt(agent, provider, model, prompt)
                except ProviderError as error:
                    pause = next(pauses, None)
                    if pause is not None and error.wait is not None:
                        pause = error.wait
                    if not error.retry or pause is None or pause > LONGEST_WAIT:
                        await self._give_up(agent)
                        raise RunStopped(f"{agent}: {error}") from None
                await asyncio.sleep(pause)

    async def _attempt(self, agent: Who, provider: Provider, model: str, prompt: Prompt) -> str:
        """One request. Whatever happens to it, its money is settled and its record closed."""
        try:
            async with asyncio.timeout(self.tools.time_limit):
                offer = await provider.offer(model, prompt)
        except TimeoutError:
            problem = f"No price came within {self.tools.time_limit:.0f} seconds"
            raise ProviderError(problem, cost_usd=Decimal(0), retry=True) from None
        reserved = usd(offer.ceiling_usd)
        await self.budget.reserve(reserved)
        try:
            call_id = await self._open(agent, reserved)
        except BaseException:
            self.budget.settle(reserved, Decimal(0))  # Nothing was sent.
            raise

        started = time.monotonic()
        output: str | None = None
        error: str | None = self.CUT_OFF
        cost: Decimal | None = None
        try:
            async with asyncio.timeout(self.tools.time_limit):
                reply = await provider.ask(model, prompt, offer)
            output, error, cost = storable(reply.text), None, reply.cost_usd
        except TimeoutError:
            error = f"No answer came within {self.tools.time_limit:.0f} seconds"
            raise ProviderError(error, cost_usd=None, retry=True) from None
        except ProviderError as failure:
            error, cost = str(failure), failure.cost_usd
            raise
        finally:
            # Without a price, the call may have cost anything up to its ceiling.
            charged = reserved if cost is None else usd(cost)
            # Money that is left over is free once the database says so too. Otherwise the
            # next call could be booked beside the full reservation of this one. Money that
            # is missing counts at once, so that no other call is sent.
            too_dear = charged > reserved
            if too_dear:
                self.budget.settle(reserved, charged)
            try:
                await finish(
                    self._close(
                        call_id,
                        duration_ms=round((time.monotonic() - started) * 1000),
                        output=output,
                        error=error,
                        cost_usd=charged,
                        cost_known=cost is not None,
                    )
                )
            finally:
                if not too_dear:
                    self.budget.settle(reserved, charged)
        self.budget.check()
        return output


class Caller(PaidCalls[Agent]):
    """Sends the requests of one run."""

    CUT_OFF = "The run ended before the answer came"

    def __init__(self, run_id: int, tools: Tools, budget: Budget) -> None:
        super().__init__(tools, budget)
        self.run_id = run_id

    async def record(self, agent: Agent, state: AgentState, **results: Any) -> None:
        async with self.tools.sessions.begin() as session:
            await session.execute(
                update(RunAgent)
                .where(RunAgent.run_id == self.run_id, RunAgent.agent_id == agent.id)
                .values(state=state, **results)
            )

    async def _give_up(self, agent: Agent) -> None:
        await self.record(agent, AgentState.FAILED)

    async def _open(self, agent: Agent, reserved: Decimal) -> int:
        """Records the call before it is sent, unless the run has no more use for it."""
        async with self.tools.sessions.begin() as session:
            status, version, about_price, in_time = (
                await session.execute(
                    select(
                        Run.status,
                        Run.prompt_version,
                        PriceQuestion.id.is_not(None),
                        func.clock_timestamp() < DEADLINE,
                    )
                    .outerjoin(EarningsEvent, EarningsEvent.id == Run.event_id)
                    .outerjoin(PriceQuestion, PriceQuestion.id == Run.event_id)
                    .where(Run.id == self.run_id)
                    # The run cannot end until this call is written. Otherwise a new run
                    # could be given the money of this one just before it is spent.
                    .with_for_update(read=True, of=Run)
                )
            ).one()
            if status != RunStatus.RUNNING:
                raise RunStopped("The run was ended while it was working")
            if not in_time:
                raise RunStopped(TOO_LATE_FOR_PRICE if about_price else TOO_LATE)
            call = AgentCall(
                run_id=self.run_id,
                agent_id=agent.id,
                # Only runs from before 0003 have none, and those have ended long ago.
                prompt_version=version or "",
                reserved_usd=reserved,
            )
            session.add(call)
            await session.execute(
                update(RunAgent)
                .where(RunAgent.run_id == self.run_id, RunAgent.agent_id == agent.id)
                .values(state=AgentState.WORKING)
            )
            await session.flush()
            return call.id

    async def _close(self, call_id: int, **results: Any) -> None:
        async with self.tools.sessions.begin() as session:
            await session.execute(update(AgentCall).where(AgentCall.id == call_id).values(results))
