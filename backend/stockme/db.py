from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import MetaData, func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    # Named constraints, so that migrations can refer to them later.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


SessionFactory = async_sessionmaker[AsyncSession]


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory: SessionFactory = request.app.state.sessions
    async with factory() as session:
        yield session


Session = Annotated[AsyncSession, Depends(get_session)]


async def one_moment(session: AsyncSession) -> None:
    """All queries that follow see the same state, whatever others write meanwhile. It has to
    come before the first of them."""
    await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})


async def database_clock(session: AsyncSession) -> datetime:
    now: datetime = (await session.scalars(select(func.clock_timestamp()))).one()
    return now


UNIQUE_VIOLATION = "23505"
# Raised by the triggers in migration 0002.
REPORT_TIME_PASSED = "SM001"
REPORT_CANNOT_REOPEN = "SM002"
ROW_NEVER_CHANGES = "SM003"
WRONG_REPORT_TIME = "SM004"  # Or another question or subject than that of its run.
# And in migration 0003.
REPORT_NOT_OUT_YET = "SM051"
RESULT_EXISTS = "SM052"
NOTHING_TO_CORRECT = "SM053"
ESTIMATE_NOT_A_NUMBER = "SM054"
# And in migration 0006.
NO_SUCH_FORECAST = "SM141"
LOCK_TOO_LONG_AGO = "SM142"
# And in migration 0009.
TOO_LATE_TO_ASK = "SM221"
# And in migration 0012.
NOT_ITS_RESULT = "SM241"
NO_IDEA = "SM242"
# And in migration 0014.
NOT_SWITCHED_ON = "SM441"
NO_AMOUNT = "SM442"
# And in migration 0015.
NOT_A_NEW_VERSION = "SM261"  # Its instructions are not those of its team and one more.
NOT_UNDER_TEST = "SM262"
TOLD_ALONE = "SM263"  # One model alone never has an instruction.


def error_code(error: DBAPIError) -> str | None:
    return getattr(error.orig, "sqlstate", None)
