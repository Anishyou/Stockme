"""The order of the agents: analysts, then bull and bear, then the judges."""

import asyncio
from collections.abc import Coroutine, Iterable, Sequence
from typing import Any

from stockme.forecasting.answers import Verdict, read_findings, read_verdict
from stockme.forecasting.calls import Caller
from stockme.forecasting.plan import Agent, Claim, Plan
from stockme.forecasting.prompts import build_prompt
from stockme.models import AgentState, Role

ANALYSTS = (Role.FILINGS, Role.NEWS, Role.NUMBERS)
DEBATERS = (Role.BULL, Role.BEAR)


async def ask_agents(plan: Plan, caller: Caller) -> list[tuple[Agent, Verdict]]:
    """The judges' verdicts. Raises RunStopped if any agent cannot do its part."""
    facts = await _investigate(plan, caller, ANALYSTS, ())
    debate = await _investigate(plan, caller, DEBATERS, facts)
    judges = [agent for agent in plan.agents if agent.role is Role.JUDGE]
    # Each judge gets the same material and nothing from another judge.
    return await _together(_judge(plan, caller, judge, facts, debate) for judge in judges)


async def _investigate(
    plan: Plan, caller: Caller, roles: Sequence[Role], facts: Sequence[Claim]
) -> list[Claim]:
    names = {document.name for document in plan.documents}

    async def investigate(agent: Agent) -> tuple[Claim, ...]:
        # The analysts are there to condense the documents. Without them, or if
        # they found nothing, the others read the documents themselves.
        prompt = build_prompt(agent.role, plan.case, plan.documents, facts, full_text=not facts)
        findings = await caller.ask(
            agent, prompt, lambda text: read_findings(text, agent.role, names)
        )
        await caller.record(
            agent,
            AgentState.DONE,
            claims=[{"text": c.text, "document": c.document} for c in findings.claims],
            claims_dropped=findings.dropped,
        )
        return findings.claims

    found = await _together(investigate(agent) for agent in plan.agents if agent.role in roles)
    return [claim for claims in found for claim in claims]


async def _judge(
    plan: Plan, caller: Caller, judge: Agent, facts: Sequence[Claim], debate: Sequence[Claim]
) -> tuple[Agent, Verdict]:
    prompt = build_prompt(
        judge.role, plan.case, plan.documents, [*facts, *debate], full_text=not facts
    )
    questions = plan.case.questions
    verdict = await caller.ask(judge, prompt, lambda text: read_verdict(text, questions))
    await caller.record(judge, AgentState.DONE, reason=verdict.reason)
    return judge, verdict


async def _together[T](jobs: Iterable[Coroutine[Any, Any, T]]) -> list[T]:
    """All results in order. The first failure cancels the rest and is raised by itself."""
    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(job) for job in jobs]
    except BaseExceptionGroup as failures:
        raise failures.exceptions[0] from None
    return [task.result() for task in tasks]
