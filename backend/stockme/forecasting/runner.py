import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import InstrumentedAttribute

from stockme.db import SessionFactory
from stockme.forecasting.budget import Budget
from stockme.forecasting.calls import Caller, Tools, finish
from stockme.forecasting.lock import lock_forecasts
from stockme.forecasting.pipeline import ask_agents
from stockme.forecasting.plan import Plan, RunStopped, load_plan
from stockme.models import AgentCall, AgentState, Run, RunAgent, RunStatus

log = logging.getLogger(__name__)

INTERRUPTED = "The service stopped during this run"
FIRST_PAUSE = 0.5
LONGEST_PAUSE = 30.0
TIME_TO_CLOSE = 5.0  # Docker kills a container ten seconds after asking it to stop.


class Runner:
    """Works on runs in the background, one task for each.

    The database decides whether a run is still open; a task only does its work.
    One process is assumed: a second one would end the runs of the first when it starts.
    """

    def __init__(
        self, tools: Tools, after_lock: Callable[[Plan], Awaitable[None]] | None = None
    ) -> None:
        self.tools = tools
        # Called once the forecasts of a run are committed. By then the run is done, so
        # nothing that happens in there can change it any more.
        self._after_lock = after_lock
        self._tasks: dict[int, asyncio.Task[None]] = {}
        self._closing = asyncio.Event()

    async def recover(self) -> None:
        """Ends all runs that are still open without a task. They cannot be picked up again."""
        await end_runs(self.tools.sessions, INTERRUPTED)

    def start(self, run_id: int) -> None:
        task = asyncio.create_task(self._work(run_id), name=f"run {run_id}")
        self._tasks[run_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(run_id, None))

    def is_working(self, run_id: int) -> bool:
        """Also true for a run that is done, until what follows the lock has ended."""
        return run_id in self._tasks

    def at_work(self) -> frozenset[int]:
        """All runs for which that is true."""
        return frozenset(self._tasks)

    async def wait(self, run_id: int) -> None:
        if task := self._tasks.get(run_id):
            await asyncio.wait([task])

    async def stop(self, run_id: int) -> None:
        """Returns when the calls in flight are closed and accounted for."""
        self._cancel([run_id])
        await self.wait(run_id)
        # A task that was cancelled before its first step has not tidied up.
        await self._end(run_id, INTERRUPTED)

    async def close(self) -> None:
        """Ends all runs, unless the database is away. Then the next start does it."""
        self._closing.set()
        self._cancel(list(self._tasks))
        try:
            async with asyncio.timeout(TIME_TO_CLOSE):
                if self._tasks:
                    await asyncio.wait(list(self._tasks.values()))
                await self.recover()
        except (SQLAlchemyError, OSError):  # A timeout is an OSError as well.
            log.warning("The database is away, so the next start has to end the open runs")
        for provider in self.tools.providers.values():
            await provider.close()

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
            if self._after_lock:
                await self._after_lock(plan)
        except RunStopped as stopped:
            error = str(stopped)
        except Exception:
            log.exception("Run %s failed", run_id)
            error = "Something went wrong inside the service. Its log says more"
        finally:
            await finish(self._end(run_id, error))

    async def _end(self, run_id: int, error: str) -> None:
        """Keeps trying while the database is away. Otherwise the run would look open for ever."""
        pause = FIRST_PAUSE
        while True:
            try:
                return await end_runs(self.tools.sessions, error, run_id)
            except (SQLAlchemyError, OSError):
                log.warning("Run %s could not be ended yet", run_id, exc_info=True)
            if self._closing.is_set():
                return
            with suppress(TimeoutError):
                await asyncio.wait_for(self._closing.wait(), pause)
            pause = min(pause * 2, LONGEST_PAUSE)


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
