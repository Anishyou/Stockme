from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from stockme.api.runs import CurrentRunner
from stockme.api.schemas import Plain
from stockme.db import Session
from stockme.forecasting.monthly import read_month, wait_for_turn
from stockme.models import BudgetLimit

router = APIRouter(tags=["budget"])


class BudgetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit_usd: Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]


class BudgetOut(BaseModel):
    """What models may cost in this calendar month (UTC)."""

    limit_usd: Plain | None = Field(description="Null until it is set. Then only free models run")
    spent_usd: Plain = Field(description="Calls in flight count with the money reserved for them")
    open_runs_usd: Plain = Field(
        description="What open runs and look backs may still spend on top of that"
    )
    left_usd: Plain = Field(description="The highest budget that a new run or look back can have")
    month_ends_at: datetime = Field(description="The first moment of the next month")


@router.get("/budget")
async def show_budget(session: Session, runner: CurrentRunner) -> BudgetOut:
    month = await read_month(session, runner.tools.providers)
    return BudgetOut(
        limit_usd=month.limit,
        spent_usd=month.spent,
        open_runs_usd=month.still_open,
        left_usd=month.left,
        month_ends_at=month.ends_at,
    )


@router.put("/budget")
async def set_budget(body: BudgetIn, session: Session, runner: CurrentRunner) -> BudgetOut:
    """Applies to runs that start from now on. Open runs keep the budget they have."""
    # A start that still goes by the old limit is written first, so the answer includes it.
    await wait_for_turn(session)
    session.add(BudgetLimit(limit_usd=body.limit_usd))
    await session.commit()
    return await show_budget(session, runner)
