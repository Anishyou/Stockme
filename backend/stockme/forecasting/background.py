import asyncio
import logging
from abc import ABC, abstractmethod
from collections.abc import Coroutine, Sequence
from contextlib import suppress
from typing import ClassVar

from sqlalchemy.exc import SQLAlchemyError

from stockme.forecasting.calls import Tools, finish
from stockme.forecasting.plan import RunStopped

log = logging.getLogger(__name__)

FIRST_PAUSE = 0.5
LONGEST_PAUSE = 30.0
TIME_TO_CLOSE = 5.0  # Docker kills a container ten seconds after asking it to stop.


class Background(ABC):
    """Pieces of paid work, each with a row in the database and a task of its own.

    The database decides whether one is still open; a task only does its work.
    One process is assumed: a second one would end the work of the first when it starts.
    """

    WHAT: ClassVar[str]  # What one piece is called in the log.
    INTERRUPTED: ClassVar[str]

    def __init__(self, tools: Tools) -> None:
        self.tools = tools
        self._tasks: dict[int, asyncio.Task[None]] = {}
        self._closing = asyncio.Event()

    @abstractmethod
    async def end_open(self, error: str, number: int | None = None) -> None:
        """Marks what is still open as failed, all of it or one, and books its open calls in
        full. Nobody will learn what those cost."""

    async def recover(self) -> None:
        """Ends all that is still open without a task. It cannot be picked up again."""
        await self.end_open(self.INTERRUPTED)

    def is_working(self, number: int) -> bool:
        return number in self._tasks

    def at_work(self) -> frozenset[int]:
        """All for which that is true."""
        return frozenset(self._tasks)

    async def wait(self, number: int) -> None:
        if task := self._tasks.get(number):
            await asyncio.wait([task])

    async def stop(self, number: int) -> None:
        """Returns when the calls in flight are closed and accounted for."""
        self._cancel([number])
        await self.wait(number)
        # A task that was cancelled before its first step has not tidied up.
        await self._end(number, self.INTERRUPTED)

    async def stop_all(self) -> None:
        """Unless the database is away. Then the next start ends what is open."""
        self._closing.set()
        self._cancel(list(self._tasks))
        try:
            async with asyncio.timeout(TIME_TO_CLOSE):
                if self._tasks:
                    await asyncio.wait(list(self._tasks.values()))
                await self.recover()
        except (SQLAlchemyError, OSError):  # A timeout is an OSError as well.
            log.warning(
                "The database is away, so the next start has to end every open %s",
                self.WHAT.lower(),
            )

    def _begin(self, number: int, work: Coroutine[None, None, None]) -> None:
        task = asyncio.create_task(self._see_through(number, work), name=f"{self.WHAT} {number}")
        self._tasks[number] = task

        def forget(_: asyncio.Task[None]) -> None:
            self._tasks.pop(number, None)
            work.close()  # A task that was cancelled before its first step never began it.

        task.add_done_callback(forget)

    def _cancel(self, numbers: Sequence[int]) -> None:
        for number in numbers:
            task = self._tasks.get(number)
            # A second cancellation would hit the task while it tidies up.
            if task and not task.cancelling():
                task.cancel()

    async def _see_through(self, number: int, work: Coroutine[None, None, None]) -> None:
        error = self.INTERRUPTED  # Stays when this task is cancelled.
        try:
            await work
        except RunStopped as stopped:
            error = str(stopped)
        except Exception:
            log.exception("%s %s failed", self.WHAT, number)
            error = "Something went wrong inside the service. Its log says more"
        finally:
            await finish(self._end(number, error))

    async def _end(self, number: int, error: str) -> None:
        """Keeps trying while the database is away. Otherwise it would look open for ever."""
        pause = FIRST_PAUSE
        while True:
            try:
                return await self.end_open(error, number)
            except (SQLAlchemyError, OSError):
                log.warning("%s %s could not be ended yet", self.WHAT, number, exc_info=True)
            if self._closing.is_set():
                return
            with suppress(TimeoutError):
                await asyncio.wait_for(self._closing.wait(), pause)
            pause = min(pause * 2, LONGEST_PAUSE)
