import logging

from fastapi import APIRouter, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from stockme.api.schemas import Health
from stockme.db import Session

router = APIRouter(tags=["health"])
log = logging.getLogger(__name__)


@router.get("/health", responses={503: {"model": Health}})
async def health(session: Session, response: Response) -> Health:
    try:
        await session.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        log.exception("The database did not answer the health check")
        response.status_code = 503
        return Health(status="unavailable", database="unreachable")
    return Health(status="ok", database="ok")
