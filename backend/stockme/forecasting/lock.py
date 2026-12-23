"""Writing the forecast. The rules that nobody can get around, such as the
deadline, are triggers in the database: see migration 0002."""

import hashlib
import json
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError

from stockme.db import REPORT_TIME_PASSED, SessionFactory, error_code
from stockme.forecasting.answers import Verdict
from stockme.forecasting.calls import TOO_LATE
from stockme.forecasting.combine import Combined, combine, reconcile
from stockme.forecasting.plan import Agent, Plan, RunStopped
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
            event = await session.get_one(
                EarningsEvent, run.event_id, with_for_update={"read": True}
            )
            for question in plan.case.questions:
                session.add(_forecast(plan, question, verdicts, event))
            run.status = RunStatus.DONE
            run.finished_at = await session.scalar(select(func.clock_timestamp()))
    except DBAPIError as error:
        if error_code(error) != REPORT_TIME_PASSED:
            raise
        raise RunStopped(TOO_LATE) from None


def _forecast(
    plan: Plan,
    question: Question,
    verdicts: Sequence[tuple[Agent, Verdict]],
    event: EarningsEvent,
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
        event.report_at,
        salt=secrets.token_hex(32),
    )
    return Forecast(
        run_id=plan.run_id,
        event_id=event.id,
        question=question,
        median=combined.median,
        geometric_mean=combined.geometric_mean,
        mean=combined.mean,
        # From the plan, not the event: this is the estimate that the judges
        # were asked about, even if it was edited since.
        eps_estimate=plan.case.eps_estimate,
        eps_basis=plan.case.eps_basis,
        currency=plan.case.currency,
        report_at=event.report_at,
        statement=statement,
        digest=hashlib.sha256(statement.encode()).hexdigest(),
        votes=votes,
    )


def write_statement(
    plan: Plan,
    question: Question,
    votes: Sequence[tuple[Agent, Vote]],
    combined: Combined,
    report_at: datetime,
    salt: str,
) -> str:
    """The canonical JSON behind the digest: sorted keys, no spaces, UTF-8.

    Numbers are text with a fixed number of digits, because programs disagree on
    how to write a float. The salt keeps others from guessing the forecast by
    trying out values until the digest fits.
    """
    case = plan.case
    content: dict[str, Any] = {
        "version": 1,
        "run": plan.run_id,
        "company": case.company,
        "ticker": case.ticker,
        "country": case.country,
        "period": case.period,
        "question": question,
        "index": case.index,
        "eps_estimate": None if case.eps_estimate is None else f"{case.eps_estimate:.4f}",
        "eps_basis": case.eps_basis,
        "currency": case.currency,
        "report_at": report_at.astimezone(UTC).isoformat(timespec="microseconds"),
        "median": _chance(combined.median),
        "geometric_mean": _chance(combined.geometric_mean),
        "mean": _chance(combined.mean),
        "lineup": {
            "id": plan.lineup_id,
            "agents": [
                {"position": agent.position, "role": agent.role, "model": agent.model}
                for agent in plan.agents
            ],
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


def _chance(value: Decimal) -> str:
    return f"{value:.6f}"
