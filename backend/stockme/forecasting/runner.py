from collections.abc import Awaitable, Callable

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.orm import InstrumentedAttribute

from stockme.db import SessionFactory
from stockme.forecasting.background import Background
from stockme.forecasting.budget import Budget
from stockme.forecasting.calls import Caller, Tools
from stockme.forecasting.lock import lock_forecasts
from stockme.forecasting.pipeline import ask_agents
from stockme.forecasting.plan import Plan, load_plan
from stockme.models import AgentCall, AgentState, Run, RunAgent, RunStatus


class Runner(Background):
    """Works on runs. One is at work until what follows the lock has ended, also if it is done."""

    WHAT = "Run"
    INTERRUPTED = "The service stopped during this run"

    def __init__(
        self, tools: Tools, after_lock: Callable[[Plan], Awaitable[None]] | None = None
    ) -> None:
        super().__init__(tools)
        # Called once the forecasts of a run are committed. By then the run is done, so
        # nothing that happens in there can change it any more.
        self._after_lock = after_lock

    def start(self, run_id: int) -> None:
        self._begin(run_id, self._work(run_id))

    async def end_open(self, error: str, number: int | None = None) -> None:
        await end_runs(self.tools.sessions, error, number)

    async def close(self) -> None:
        """Ends all runs, and then nobody can ask a model any more."""
        await self.stop_all()
        await self.close_providers()

    async def close_providers(self) -> None:
        for provider in self.tools.providers.values():
            await provider.close()

    async def _work(self, run_id: int) -> None:
        plan = await load_plan(self.tools.sessions, run_id)
        caller = Caller(run_id, self.tools, Budget(plan.budget_usd))
        await lock_forecasts(self.tools.sessions, plan, await ask_agents(plan, caller))
        if self._after_lock:
            await self._after_lock(plan)


async def end_runs(sessions: SessionFactory, error: str, run_id: int | None = None) -> None:
    """Marks open runs as failed and closes whatever ended runs left open.

    A run that is already done or cancelled keeps its status.
    """

    def concerned(column: InstrumentedAttribute[int]) -> ColumnElement[bool]:
        ended = column.in_(select(Run.id).where(Run.status != RunStatus.RUNNING))
        return ended if run_id is None else ended & (column == run_id)

    failed = update(Run).where(Run.status == RunStatus.RUNNING)
    if run_id is not None:
        failed = failed.where(Run.id == run_id)
    async with sessions.begin() as session:
        await session.execute(
            failed.values(status=RunStatus.FAILED, error=error, finished_at=func.clock_timestamp())
        )
        await session.execute(
            update(RunAgent)
            .where(
                RunAgent.state.in_([AgentState.WAITING, AgentState.WORKING]),
                concerned(RunAgent.run_id),
            )
            .values(state=AgentState.STOPPED)
        )
        # Nobody will learn what these cost, so they count in full.
        await session.execute(
            update(AgentCall)
            .where(AgentCall.cost_usd.is_(None), concerned(AgentCall.run_id))
            .values(cost_usd=AgentCall.reserved_usd, cost_known=False, error=error)
        )
