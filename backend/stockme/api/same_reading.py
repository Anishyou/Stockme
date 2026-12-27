"""What another run about the same report or price question has read, for a run that has to stand
beside it: one model alone counts only if it knew the same, see docs/specs/034-comparison.md."""

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.chat.estimate import DocumentSize
from stockme.forecasting.obstacles import CannotStart
from stockme.models import Forecast, ReportMark, Run, RunDocument


async def _check(session: AsyncSession, run_id: int, subject_id: int | None) -> None:
    """The documents of a run that has locked are older than its lock, so nobody gets anything
    this way that came later."""
    about = await session.scalar(select(Run.event_id).where(Run.id == run_id))
    if about is None or about != subject_id:
        raise CannotStart(409, "The run whose documents were asked for is about something else")
    locked = select(Forecast.id).where(Forecast.run_id == run_id).exists()
    if not await session.scalar(select(locked)):
        raise CannotStart(409, "The run whose documents were asked for has not locked a forecast")


async def documents_of(
    session: AsyncSession, run_id: int, subject_id: int
) -> Sequence[RunDocument]:
    """As they were, in the same order, with the table of past share prices among them"""
    await _check(session, run_id, subject_id)
    documents = select(RunDocument).where(RunDocument.run_id == run_id).order_by(RunDocument.id)
    return (await session.scalars(documents)).all()


async def sizes_of(
    session: AsyncSession, run_id: int, subject_id: int | None
) -> list[DocumentSize]:
    """The same for an estimate, without the long texts"""
    await _check(session, run_id, subject_id)
    size = func.octet_length
    rows = await session.execute(
        select(
            size(RunDocument.text),
            size(RunDocument.title),
            size(RunDocument.url),
            RunDocument.report,
        )
        .where(RunDocument.run_id == run_id)
        .order_by(RunDocument.id)
    )
    return [
        DocumentSize(text, title, address, ReportMark(report) if report else None)
        for text, title, address, report in rows
    ]
