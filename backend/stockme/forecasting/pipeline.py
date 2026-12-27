"""The order of the agents: analysts, then bull and bear, then the judges."""

import asyncio
from collections.abc import Collection, Coroutine, Iterable, Sequence
from typing import Any

from stockme.forecasting.answers import Verdict, read_findings, read_verdict
from stockme.forecasting.calls import Caller
from stockme.forecasting.changes import (
    as_stored,
    build_changes_prompt,
    can_compare,
    read_changes,
    texts_of,
    without_repeats,
)
from stockme.forecasting.plan import Agent, Claim, Document, Plan
from stockme.forecasting.prompts import Material, build_prompt, gather_material
from stockme.models import AgentState, ReportMark, Role

ANALYSTS = (Role.FILINGS, Role.NEWS, Role.NUMBERS)  # Who condenses the documents.
FIRST_STAGE = (*ANALYSTS, Role.CHANGES)
DEBATERS = (Role.BULL, Role.BEAR)


def reads_earlier_report(roles: Collection[Role]) -> bool:
    """Besides the agent that compares it, whoever reads the documents without analysts gets it.
    So one model alone knows what the agents know."""
    return Role.CHANGES in roles or not set(ANALYSTS) & set(roles)


async def ask_agents(plan: Plan, caller: Caller) -> list[tuple[Agent, Verdict]]:
    """The judges' verdicts. Raises RunStopped if any agent cannot do its part."""
    facts = await _read(plan, caller)
    debate = await _investigate(plan, caller, DEBATERS, _for_the_others(plan, facts))
    # Each judge gets the same material and nothing from another judge.
    material = _for_the_others(plan, facts, debate)
    judges = [agent for agent in plan.agents if agent.role is Role.JUDGE]
    return await _together(_judge(plan, caller, judge, material) for judge in judges)


async def _read(plan: Plan, caller: Caller) -> list[Claim]:
    """The analysts, who never see the earlier report, and at the same time whoever compares."""
    recent = gather_material(plan.case, _recent(plan.documents), (), full_text=True)
    analysts, changes = await _together(
        [
            _investigate(plan, caller, ANALYSTS, recent),
            _compare(plan, caller),
        ]
    )
    return [*analysts, *changes]


def _recent(documents: Sequence[Document]) -> list[Document]:
    return [document for document in documents if document.report is not ReportMark.EARLIER]


def _for_the_others(plan: Plan, facts: Sequence[Claim], debate: Sequence[Claim] = ()) -> Material:
    """The analysts are there to condense the documents. Without them, or if they found nothing,
    the others read the documents themselves."""
    full_text = not any(claim.role in ANALYSTS for claim in facts)
    documents: Sequence[Document] = plan.documents
    seen = full_text and reads_earlier_report({agent.role for agent in plan.agents})
    if not (seen or any(claim.change for claim in facts)):
        documents = _recent(documents)
    return gather_material(plan.case, documents, [*facts, *debate], full_text=full_text)


async def _investigate(
    plan: Plan, caller: Caller, roles: Sequence[Role], material: Material
) -> list[Claim]:
    async def investigate(agent: Agent) -> tuple[Claim, ...]:
        findings = await caller.ask(
            agent,
            build_prompt(agent.role, material, plan.instructions),
            lambda text: read_findings(text, agent.role, material.names),
        )
        await _record(caller, agent, findings.claims, findings.dropped)
        return findings.claims

    found = await _together(investigate(agent) for agent in plan.agents if agent.role in roles)
    return [claim for claims in found for claim in claims]


async def _compare(plan: Plan, caller: Caller) -> list[Claim]:
    """Without two reports nobody is called. Why not was written down when the run started."""
    agents = [agent for agent in plan.agents if agent.role is Role.CHANGES]
    if not can_compare(plan.documents):
        for agent in agents:
            await caller.record(agent, AgentState.DONE)
        return []
    reports = [document for document in plan.documents if document.report]
    material = gather_material(plan.case, reports, (), full_text=True)
    texts = texts_of(reports)

    async def compare(agent: Agent) -> tuple[Claim, ...]:
        findings = await caller.ask(
            agent,
            build_changes_prompt(reports, material, plan.instructions),
            lambda text: read_changes(text, texts),
        )
        await _record(caller, agent, findings.claims, findings.dropped)
        return findings.claims

    found = await _together(compare(agent) for agent in agents)
    return without_repeats(claim for claims in found for claim in claims)


async def _record(caller: Caller, agent: Agent, claims: Sequence[Claim], dropped: int) -> None:
    await caller.record(
        agent,
        AgentState.DONE,
        claims=[as_stored(claim) for claim in claims],
        claims_dropped=dropped,
    )


async def _judge(
    plan: Plan, caller: Caller, judge: Agent, material: Material
) -> tuple[Agent, Verdict]:
    questions = material.case.questions
    verdict = await caller.ask(
        judge,
        build_prompt(judge.role, material, plan.instructions),
        lambda text: read_verdict(text, questions),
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
