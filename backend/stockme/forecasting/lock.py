"""Writing the forecast. The rules that nobody can get around, such as the
deadline, are triggers in the database: see migrations 0002 and 0009."""

import hashlib
import json
import secrets
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError

from stockme.db import REPORT_TIME_PASSED, SessionFactory, error_code
from stockme.forecasting.answers import Verdict
from stockme.forecasting.calls import TOO_LATE, TOO_LATE_FOR_PRICE
from stockme.forecasting.combine import Combined, combine, reconcile
from stockme.forecasting.plan import Agent, Case, Plan, PriceCase, RunStopped
from stockme.models import EarningsEvent, Forecast, Question, Run, RunStatus, Vote


async def lock_forecasts(
    sessions: SessionFactory, plan: Plan, verdicts: Sequence[tuple[Agent, Verdict]]
) -> None:
    """Writes all forecasts and ends the run in one transaction, or writes nothing."""
    try:
        async with sessions.begin() as session:
            # Both rows stay locked until the commit. A cancellation or a new report
            # time therefore comes either before this, and counts, or after it.
            run = await session.get_one(Run, plan.run_id, with_for_update=True)
            if run.status != RunStatus.RUNNING:
                raise RunStopped("The run was ended while it was working")
            if isinstance(plan.case, PriceCase):
                deadline = plan.case.lock_before  # Of a row that never changes.
            else:
                event = await session.get_one(
                    EarningsEvent, run.event_id, with_for_update={"read": True}
                )
                deadline = event.report_at
            for question in plan.case.questions:
                session.add(_forecast(plan, question, verdicts, run.event_id, deadline))
            run.status = RunStatus.DONE
            run.finished_at = await session.scalar(select(func.clock_timestamp()))
    except DBAPIError as error:
        if error_code(error) != REPORT_TIME_PASSED:
            raise
        about_price = isinstance(plan.case, PriceCase)
        raise RunStopped(TOO_LATE_FOR_PRICE if about_price else TOO_LATE) from None


def _forecast(
    plan: Plan,
    question: Question,
    verdicts: Sequence[tuple[Agent, Verdict]],
    event_id: int,
    deadline: datetime,
) -> Forecast:
    answers = [(judge, verdict.answers[question]) for judge, verdict in verdicts]
    votes = [
        Vote(agent_id=judge.id, yes=a.yes, no=a.no, probability=reconcile(a.yes, a.no))
        for judge, a in answers
    ]
    combined = combine([vote.probability for vote in votes])
    statement = write_statement(
        plan,
        question,
        [(judge, vote) for (judge, _), vote in zip(answers, votes, strict=True)],
        combined,
        deadline,
        salt=secrets.token_hex(32),
    )
    return Forecast(
        run_id=plan.run_id,
        event_id=event_id,
        question=question,
        median=combined.median,
        geometric_mean=combined.geometric_mean,
        mean=combined.mean,
        # From the plan, not the event: this is the estimate that the judges
        # were asked about, even if it was edited since.
        eps_estimate=plan.case.eps_estimate if isinstance(plan.case, Case) else None,
        eps_basis=plan.case.eps_basis if isinstance(plan.case, Case) else None,
        currency=plan.case.currency,
        report_at=deadline,
        statement=statement,
        digest=hashlib.sha256(statement.encode()).hexdigest(),
        votes=votes,
    )


def write_statement(
    plan: Plan,
    question: Question,
    votes: Sequence[tuple[Agent, Vote]],
    combined: Combined,
    deadline: datetime,
    salt: str,
) -> str:
    """The canonical JSON behind the digest: sorted keys, no spaces, UTF-8.

    Numbers are text with a fixed number of digits, because programs disagree on
    how to write a float. The salt keeps others from guessing the forecast by
    trying out values until the digest fits.
    """
    case = plan.case
    asked = (
        _price_terms(case, deadline)
        if isinstance(case, PriceCase)
        else _earnings_terms(case, deadline)
    )
    content: dict[str, Any] = {
        **asked,
        "version": 1,
        "run": plan.run_id,
        "company": case.company,
        "ticker": case.ticker,
        "country": case.country,
        "question": question,
        "currency": case.currency,
        "median": _chance(combined.median),
        "geometric_mean": _chance(combined.geometric_mean),
        "mean": _chance(combined.mean),
        "lineup": {
            "id": plan.lineup_id,
            "agents": [
                {"position": agent.position, "role": agent.role, "model": agent.model}
                for agent in plan.agents
            ],
            # Left out where there is none, so that those statements stay as they always were.
            **(
                {"instructions": [asdict(one) for one in plan.instructions]}
                if plan.instructions
                else {}
            ),
        },
        "votes": [
            {
                "agent": judge.position,
                "yes": _chance(vote.yes),
                "no": _chance(vote.no),
                "probability": _chance(vote.probability),
            }
            for judge, vote in votes
        ],
        "salt": salt,
    }
    return json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _earnings_terms(case: Case, report_at: datetime) -> dict[str, Any]:
    return {
        "period": case.period,
        "index": case.index,
        "eps_estimate": None if case.eps_estimate is None else f"{case.eps_estimate:.4f}",
        "eps_basis": case.eps_basis,
        "report_at": _moment(report_at),
    }


def _price_terms(case: PriceCase, lock_before: datetime) -> dict[str, Any]:
    """The whole question as a sentence, and each part of it for programs."""
    return {
        "asked": case.sentence,
        "day": case.day.isoformat(),
        "level": f"{case.level:.4f}",
        "level_kind": case.level_kind,
        "last_close": f"{case.last_close:.4f}",
        "last_close_day": case.last_close_day.isoformat(),
        "horizon": case.horizon,
        "lock_before": _moment(lock_before),
        "closes_at": _moment(case.closes_at),
    }


def _moment(at: datetime) -> str:
    return at.astimezone(UTC).isoformat(timespec="microseconds")


def _chance(value: Decimal) -> str:
    return f"{value:.6f}"
