"""What all runs together may spend in a calendar month (UTC)."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from stockme.chat.phrases import exact
from stockme.forecasting.obstacles import BlockedBy, Obstacle
from stockme.models import AgentCall, BudgetLimit, LineupAgent, Run, RunStatus
from stockme.providers import Providers, split_model

# Taken to start a paid run and to change the limit. Any number will do, as long as
# nothing else locks the same one.
STARTING_A_PAID_RUN = 10_010


@dataclass(frozen=True)
class Month:
    starts_at: datetime
    ends_at: datetime
    limit: Decimal | None  # None: never set.
    spent: Decimal
    open_runs: Decimal  # What they may still spend on top of what is spent.

    @property
    def left(self) -> Decimal:
        """Zero, not less, if the limit was lowered below what is already taken."""
        return max((self.limit or Decimal(0)) - self.spent - self.open_runs, Decimal(0))


def month_of(moment: datetime) -> tuple[datetime, datetime]:
    """The first moment of its month and of the next one, in UTC."""
    start = moment.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return start, (start + timedelta(days=32)).replace(day=1)


async def wait_for_turn(session: AsyncSession) -> None:
    """Paid starts and new limits go one by one. The turn lasts until the transaction ends."""
    await session.execute(select(func.pg_advisory_xact_lock(STARTING_A_PAID_RUN)))


async def read_month(session: AsyncSession, providers: Providers) -> Month:
    now = (await session.scalars(select(func.clock_timestamp()))).one()
    starts_at, ends_at = month_of(now)
    limit = await session.scalar(
        select(BudgetLimit.limit_usd).order_by(BudgetLimit.id.desc()).limit(1)
    )

    this_month = AgentCall.started_at >= starts_at
    # The same as the budget of a run: an open call counts with all it may cost.
    booked = func.coalesce(func.sum(func.coalesce(AgentCall.cost_usd, AgentCall.reserved_usd)), 0)
    spent = select(booked).where(this_month).scalar_subquery()

    # A run may still spend its budget less what is booked for it, in whichever month.
    # An open call from last month is the exception: it does not count in this month,
    # but may still give its money back to the run, which can then spend it here.
    used = (
        select(booked)
        .where(AgentCall.run_id == Run.id, or_(AgentCall.cost_usd.is_not(None), this_month))
        .correlate(Run)
        .scalar_subquery()
    )
    free = [name for name, provider in providers.items() if provider.free]
    has_paid_model = (
        select(LineupAgent.id)
        .where(
            LineupAgent.lineup_id == Run.lineup_id,
            func.split_part(LineupAgent.model, ":", 1).not_in(free),
        )
        .correlate(Run)
        .exists()
    )
    # Never below zero for one run: if a call cost more than was reserved for it, that
    # must not hide what the other runs may spend.
    open_runs = (
        select(func.coalesce(func.sum(func.greatest(Run.budget_usd - used, 0)), 0))
        .where(Run.status == RunStatus.RUNNING, has_paid_model)
        .scalar_subquery()
    )
    # One statement for both, so that a call booked meanwhile cannot slip between them.
    row = (await session.execute(select(spent, open_runs))).one()
    return Month(starts_at, ends_at, limit, spent=row[0], open_runs=row[1])


def only_free(models: Collection[str], providers: Providers) -> bool:
    """A model without a key counts as one that costs money."""
    found = (providers.get(split_model(model)[0]) for model in models)
    return all(provider is not None and provider.free for provider in found)


async def refuse_run(
    session: AsyncSession, models: Collection[str], budget: Decimal, providers: Providers
) -> str | None:
    """Why a run may not start now, or None if its whole budget still fits.

    The run has to be written in the same transaction. The next start then sees it, and
    two cannot both take the last dollar.
    """
    if only_free(models, providers):
        return None
    await wait_for_turn(session)
    obstacle = await foresee_refusal(session, models, budget, providers)
    return obstacle.text if obstacle else None


async def foresee_refusal(
    session: AsyncSession, models: Collection[str], budget: Decimal, providers: Providers
) -> Obstacle | None:
    """What refuse_run would say at this moment. It only looks, so another start can still
    take the money."""
    if only_free(models, providers):
        return None
    month = await read_month(session, providers)
    if not month.limit:
        return Obstacle(
            BlockedBy.NO_BUDGET,
            "There is no monthly budget, so only free models can run. Set one first",
        )
    if budget > month.left:
        left = month.left.quantize(Decimal("0.0001"), ROUND_DOWN)  # Never more than there is.
        return Obstacle(
            BlockedBy.BUDGET_TOO_LOW,
            f"This run may cost up to {exact(budget)}, but only {exact(left)} of the monthly "
            f"budget of {exact(month.limit)} is left. Open runs count with all that they may still "
            "spend",
        )
    return None
