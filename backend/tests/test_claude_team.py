"""From test agents to Claude in one step. See docs/specs/046-before-real-use.md."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx2
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from stockme.chat.lineup import CLAUDE_TEAM, DEFAULT_COUNTS, Defaults, _in_turn
from stockme.config import Settings
from stockme.main import create_app
from stockme.models import Role
from stockme.providers import Anthropic, Fake
from stockme.providers.anthropic import TARIFFS


def nobody(request: httpx2.Request) -> httpx2.Response:
    raise AssertionError(f"A model was asked: {request.url}")


@pytest.fixture
async def with_claude(settings: Settings) -> AsyncIterator[AsyncClient]:
    claude = Anthropic(SecretStr("made-up"), httpx2.MockTransport(nobody))
    app = create_app(settings, {"fake": Fake(), "anthropic": claude})
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client,
    ):
        yield client


def usual_team() -> dict[str, Any]:
    agents = [
        {"role": role, "model": model}
        for role, number in DEFAULT_COUNTS.items()
        for model in _in_turn(CLAUDE_TEAM[role], number)
    ]
    return {"name": "Claude", "agents": agents}


async def test_it_says_whether_a_key_is_there(
    client: AsyncClient, with_claude: AsyncClient
) -> None:
    assert (await client.get("/api/claude-team")).json()["connected"] is False
    team = (await with_claude.get("/api/claude-team")).json()
    assert team["connected"] is True
    assert set(team["models"]) == set(Role)


def test_each_of_its_models_has_a_price() -> None:
    names = {model for models in CLAUDE_TEAM.values() for model in models}
    assert {name.removeprefix("anthropic:") for name in names} <= TARIFFS.keys()


async def test_its_usual_cost_is_known_and_fits_and_the_budget_still_decides(
    with_claude: AsyncClient,
) -> None:
    company = {"name": "Microsoft", "ticker": "MSFT", "country": "US"}
    company_id = (await with_claude.post("/api/companies", json=company)).json()["id"]
    report = {
        "period": "2027-Q1",
        "report_at": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
        "eps_basis": "gaap",
        "currency": "USD",
    }
    event = (await with_claude.post(f"/api/companies/{company_id}/events", json=report)).json()
    body = {"message": "", "draft": {"event_id": event["id"], "lineup": usual_team()}}
    answer = (await with_claude.post("/api/chat", json=body)).json()
    # With the most that a run ever reads, since nothing is stored.
    assert Decimal("0.10") < Decimal(answer["estimate"]["estimated_usd"]) < Decimal("1.00")
    assert (answer["can_start"], answer["blocked_by"]) == (False, "no_budget")


async def test_who_joins_a_team_of_claude_is_no_test_agent(with_claude: AsyncClient) -> None:
    async def say(message: str, lineup: dict[str, Any]) -> dict[str, Any]:
        body = {"message": message, "draft": {"lineup": lineup}}
        answer: dict[str, Any] = (await with_claude.post("/api/chat", json=body)).json()
        return answer["draft"]["lineup"]  # type: ignore[no-any-return]

    without = await say("without news and bull", usual_team())
    assert await say("add news and the bull back", without) == usual_team()
    more = await say("9 judges", usual_team())
    judges = [agent["model"] for agent in more["agents"] if agent["role"] == "judge"]
    assert judges == _in_turn(CLAUDE_TEAM[Role.JUDGE], 9)
    # A single test agent among them, and it stays as it was.
    without["agents"][0]["model"] = "fake:steady"
    mixed = await say("add news back", without)
    assert {"role": "news", "model": "fake:steady"} in mixed["agents"]


async def test_no_test_agent_joins_any_team_that_is_real(client: AsyncClient) -> None:
    models = {"news": "openrouter:v/small", "bull": "openrouter:v/big", "judge": "openrouter:v/top"}
    agents = [{"role": role, "model": model} for role, model in models.items()]
    draft = {"lineup": {"name": "Own", "agents": agents}}
    body = {"message": "add filings and the bear back", "draft": draft}
    answer = (await client.post("/api/chat", json=body)).json()
    assert {agent["role"]: agent["model"] for agent in answer["draft"]["lineup"]["agents"]} == {
        **models,
        "filings": "openrouter:v/small",
        "bear": "openrouter:v/big",
    }


def test_real_models_of_the_settings_come_first() -> None:
    defaults = Defaults(
        Settings(
            default_model="anthropic:claude-opus-5-6", judge_models=["anthropic:claude-opus-5-6"]
        )
    )
    assert defaults.beside(defaults.lineup().agents) is defaults
