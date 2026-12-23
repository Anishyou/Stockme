import asyncio
import logging
from collections.abc import Sequence

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.orm import InstrumentedAttribute

from stockme.db import SessionFactory
from stockme.forecasting.budget import Budget
from stockme.forecasting.calls import Caller, Tools, finish
from stockme.forecasting.lock import lock_forecasts
from stockme.forecasting.pipeline import ask_agents
from stockme.forecasting.plan import RunStopped, load_plan
from stockme.models import AgentCall, AgentState, Run, RunAgent, RunStatus

log = logging.getLogger(__name__)

INTERRUPTED = "The service stopped during this run"


class Runner:
    """Works on runs in the background, one task for each.

    The database decides whether a run is still open; a task only does its work.
    One process is assumed: a second one would end the runs of the first when it starts.
    """

    def __init__(self, tools: Tools) -> None:
        self.tools = tools
        self._tasks: dict[int, asyncio.Task[None]] = {}

    async def recover(self) -> None:
        """Ends all runs that are still open without a task. They cannot be picked up again."""
        await end_runs(self.tools.sessions, INTERRUPTED)

    def start(self, run_id: int) -> None:
        task = asyncio.create_task(self._work(run_id), name=f"run {run_id}")
        self._tasks[run_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(run_id, None))

    async def wait(self, run_id: int) -> None:
        if task := self._tasks.get(run_id):
            await asyncio.wait([task])

    async def stop(self, run_id: int) -> None:
        """Returns when the calls in flight are closed and accounted for."""
        self._cancel([run_id])
        await self.wait(run_id)
        # A task that was cancelled before its first step has not tidied up.
        await end_runs(self.tools.sessions, INTERRUPTED, run_id)

    async def close(self) -> None:
        self._cancel(list(self._tasks))
        if self._tasks:
            await asyncio.wait(list(self._tasks.values()))
        for provider in self.tools.providers.values():
            await provider.close()
        await self.recover()

    def _cancel(self, run_ids: Sequence[int]) -> None:
        for run_id in run_ids:
            task = self._tasks.get(run_id)
            # A second cancellation would hit the task while it tidies up.
            if task and not task.cancelling():
                task.cancel()

    async def _work(self, run_id: int) -> None:
        error = INTERRUPTED  # Stays when this task is cancelled.
        try:
            plan = await load_plan(self.tools.sessions, run_id)
            caller = Caller(run_id, self.tools, Budget(plan.budget_usd))
            await lock_forecasts(self.tools.sessions, plan, await ask_agents(plan, caller))
        except RunStopped as stopped:
            error = str(stopped)
        except Exception:
            log.exception("Run %s failed", run_id)
            error = "Something went wrong inside the service. Its log says more"
        finally:
            await finish(end_runs(self.tools.sessions, error, run_id))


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
