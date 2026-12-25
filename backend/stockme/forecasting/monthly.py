"""What all runs and look backs together may spend in a calendar month (UTC)."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import ColumnElement, ScalarSelect, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from stockme.chat.phrases import exact
from stockme.forecasting.obstacles import BlockedBy, Obstacle, Shortage
from stockme.models import (
    AgentCall,
    BudgetLimit,
    LineupAgent,
    LookBack,
    LookBackCall,
    LookBackStatus,
    Run,
    RunStatus,
)
from stockme.providers import Providers, split_model

# Taken to start a paid run or look back and to change the limit. Any number will do, as long as
# nothing else locks the same one.
STARTING_A_PAID_RUN = 10_010


@dataclass(frozen=True)
class Month:
    starts_at: datetime
    ends_at: datetime
    limit: Decimal | None  # None: never set.
    spent: Decimal
    # What open runs and look backs may still spend on top of what is spent.
    still_open: Decimal

    @property
    def left(self) -> Decimal:
        """Zero, not less, if the limit was lowered below what is already taken."""
        return max((self.limit or Decimal(0)) - self.spent - self.still_open, Decimal(0))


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

    free = [name for name, provider in providers.items() if provider.free]
    run_has_paid_model = (
        select(LineupAgent.id)
        .where(LineupAgent.lineup_id == Run.lineup_id, _is_paid(LineupAgent.model, free))
        .correlate(Run)
        .exists()
    )
    open_runs = _may_still_spend(
        Run.budget_usd - _used(AgentCall, AgentCall.run_id == Run.id, starts_at).correlate(Run),
        (Run.status == RunStatus.RUNNING) & run_has_paid_model,
    )
    own_calls = _used(LookBackCall, LookBackCall.look_back_id == LookBack.id, starts_at)
    open_look_backs = _may_still_spend(
        LookBack.limit_usd - own_calls.correlate(LookBack),
        (LookBack.status == LookBackStatus.RUNNING) & _is_paid(LookBack.model, free),
    )
    spent = _spent(AgentCall, starts_at) + _spent(LookBackCall, starts_at)
    # One statement for all, so that a call booked meanwhile cannot slip between them.
    row = (await session.execute(select(spent, open_runs + open_look_backs))).one()
    return Month(starts_at, ends_at, limit, spent=row[0], still_open=row[1])


type _Calls = type[AgentCall] | type[LookBackCall]


def _booked(calls: _Calls) -> ColumnElement[Decimal]:
    """The same as the budget of a run: an open call counts with all it may cost."""
    return func.coalesce(func.sum(func.coalesce(calls.cost_usd, calls.reserved_usd)), 0)


def _spent(calls: _Calls, since: datetime) -> ScalarSelect[Decimal]:
    return select(_booked(calls)).where(calls.started_at >= since).scalar_subquery()


def _used(calls: _Calls, own: ColumnElement[bool], since: datetime) -> ScalarSelect[Decimal]:
    """What is booked for one run or look back, in whichever month. An open call from last month
    is the exception: it does not count in this month, but may still give its money back to its
    run, which can then spend it here."""
    counts = or_(calls.cost_usd.is_not(None), calls.started_at >= since)
    return select(_booked(calls)).where(own, counts).scalar_subquery()


def _may_still_spend(
    left: ColumnElement[Decimal], is_open: ColumnElement[bool]
) -> ScalarSelect[Decimal]:
    """Never below zero for one of them: if a call cost more than was reserved for it, that
    must not hide what the others may spend."""
    return (
        select(func.coalesce(func.sum(func.greatest(left, 0)), 0)).where(is_open).scalar_subquery()
    )


def _is_paid(model: InstrumentedAttribute[str], free: Collection[str]) -> ColumnElement[bool]:
    return func.split_part(model, ":", 1).not_in(free)


def only_free(models: Collection[str], providers: Providers) -> bool:
    """A model without a key counts as one that costs money."""
    found = (providers.get(split_model(model)[0]) for model in models)
    return all(provider is not None and provider.free for provider in found)


async def refuse_run(
    session: AsyncSession, models: Collection[str], budget: Decimal, providers: Providers
) -> str | None:
    """Why a run may not start now, or None if its whole budget still fits."""
    obstacle = await take_turn(session, models, budget, providers)
    return obstacle.text if obstacle else None


async def take_turn(
    session: AsyncSession,
    models: Collection[str],
    budget: Decimal,
    providers: Providers,
    what: str = "run",
) -> Obstacle | None:
    """What stands in the way of a run or look back now, once nobody else is starting one.

    It has to be written in the same transaction. The next start then sees it, and
    two cannot both take the last dollar.
    """
    if only_free(models, providers):
        return None
    await wait_for_turn(session)
    return await foresee_refusal(session, models, budget, providers, what)


async def foresee_refusal(
    session: AsyncSession,
    models: Collection[str],
    budget: Decimal,
    providers: Providers,
    what: str = "run",
) -> Obstacle | None:
    """What take_turn would say at this moment. It only looks, so another start can still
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
            f"This {what} may cost up to {exact(budget)}, but only {exact(left)} of the monthly "
            f"budget of {exact(month.limit)} is left. Open runs and look backs count with all that "
            "they may still spend",
            Shortage(month.limit, month.left, budget),
        )
    return None
