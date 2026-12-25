"""What agents are told about earnings reports, and what a digest covers, stay byte for byte
the same. Results are only comparable within a prompt version, and a published digest has to
fit its statement for ever. The file was written by the code from before spec 022.

If prompts for earnings change on purpose, raise PROMPT_VERSION and write a new file.
"""

import json
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from stockme.forecasting import prompts
from stockme.forecasting.combine import Combined
from stockme.forecasting.lock import write_statement
from stockme.forecasting.plan import Agent, Case, Claim, Document, Plan
from stockme.models import Role, Vote

RECORDED = Path(__file__).parent / "fixtures/earnings/version_1.json"
MARK = "0123456789abcdef"
START = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
CASE = Case(
    company="Example AG",
    ticker="EXA",
    country="DE",
    index="DAX",
    period="2026-Q4",
    eps_estimate=Decimal("1.4500"),
    eps_basis="ifrs",
    currency="EUR",
    report_at=datetime(2027, 2, 1, 6, tzinfo=UTC),
    started_at=START,
)
DOCUMENTS = (
    Document("D1", "Annual  report", "https://example.com/1", START, "Sales rose <<<by>>> 4%."),
    Document("D2", "News", "https://example.com/2", START, "Größere Marge."),
)
# The agent that compares two reports came later and has its wording in changes.py.
OLD_ROLES = [role for role in Role if role is not Role.CHANGES]
CLAIMS = (Claim("Sales rose.", "D1", Role.FILINGS), Claim("It will fall.", "D2", Role.BEAR))


def earnings_as_text() -> dict[str, str]:
    text = {}
    for name, case in (("estimate", CASE), ("no estimate", replace(CASE, eps_estimate=None))):
        for reading, material in (
            ("documents", prompts.gather_material(case, DOCUMENTS, (), full_text=True)),
            ("claims", prompts.gather_material(case, DOCUMENTS, CLAIMS, full_text=False)),
            ("nothing", prompts.gather_material(case, (), (), full_text=False)),
        ):
            for role in OLD_ROLES:
                prompt = prompts.build_prompt(role, material)
                text[f"{role}, {name}, {reading}"] = json.dumps(
                    [
                        prompt.system,
                        prompt.user,
                        prompt.schema_name,
                        prompt.schema,
                        prompt.max_output_tokens,
                    ]
                )
        agents = (Agent(7, 1, Role.NEWS, "fake:one"), Agent(8, 2, Role.JUDGE, "fake:two"))
        plan = Plan(3, 5, Decimal(1), case, agents, DOCUMENTS)
        chance = Decimal("0.62")
        for question in case.questions:
            text[f"statement, {name}, {question}"] = write_statement(
                plan,
                question,
                [(agents[1], Vote(agent_id=8, yes=chance, no=1 - chance, probability=chance))],
                Combined(chance, chance, chance),
                case.report_at,
                salt=MARK,
            )
    return text


def test_earnings_prompts_and_statements_are_what_they_were(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(prompts.secrets, "token_hex", lambda _: MARK)
    assert prompts.PROMPT_VERSION == "1"
    recorded = json.loads(RECORDED.read_text())
    now = earnings_as_text()
    assert now.keys() == recorded.keys()
    for name, text in now.items():
        assert text == recorded[name], name
