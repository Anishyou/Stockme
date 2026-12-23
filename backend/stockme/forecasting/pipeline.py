"""The order of the agents: analysts, then bull and bear, then the judges."""

import asyncio
from collections.abc import Coroutine, Iterable, Sequence
from typing import Any

from stockme.forecasting.answers import Verdict, read_findings, read_verdict
from stockme.forecasting.calls import Caller
from stockme.forecasting.plan import Agent, Claim, Plan
from stockme.forecasting.prompts import Material, build_prompt, gather_material
from stockme.models import AgentState, Role

ANALYSTS = (Role.FILINGS, Role.NEWS, Role.NUMBERS)
DEBATERS = (Role.BULL, Role.BEAR)


async def ask_agents(plan: Plan, caller: Caller) -> list[tuple[Agent, Verdict]]:
    """The judges' verdicts. Raises RunStopped if any agent cannot do its part."""
    facts = await _investigate(plan, caller, ANALYSTS, ())
    debate = await _investigate(plan, caller, DEBATERS, facts)
    # Each judge gets the same material and nothing from another judge.
    material = gather_material(plan.case, plan.documents, [*facts, *debate], full_text=not facts)
    judges = [agent for agent in plan.agents if agent.role is Role.JUDGE]
    return await _together(_judge(caller, judge, material) for judge in judges)


async def _investigate(
    plan: Plan, caller: Caller, roles: Sequence[Role], facts: Sequence[Claim]
) -> list[Claim]:
    agents = [agent for agent in plan.agents if agent.role in roles]
    if not agents:
        return []
    # The analysts are there to condense the documents. Without them, or if they
    # found nothing, the others read the documents themselves.
    material = gather_material(plan.case, plan.documents, facts, full_text=not facts)

    async def investigate(agent: Agent) -> tuple[Claim, ...]:
        findings = await caller.ask(
            agent,
            build_prompt(agent.role, material),
            lambda text: read_findings(text, agent.role, material.names),
        )
        await caller.record(
            agent,
            AgentState.DONE,
            claims=[{"text": c.text, "document": c.document} for c in findings.claims],
            claims_dropped=findings.dropped,
        )
        return findings.claims

    found = await _together(investigate(agent) for agent in agents)
    return [claim for claims in found for claim in claims]


async def _judge(caller: Caller, judge: Agent, material: Material) -> tuple[Agent, Verdict]:
    questions = material.case.questions
    verdict = await caller.ask(
        judge, build_prompt(judge.role, material), lambda text: read_verdict(text, questions)
    )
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
