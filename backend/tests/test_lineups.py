from typing import Any

import pytest
from httpx import AsyncClient

from tests.helpers import add_lineup


async def test_a_lineup_keeps_the_order_of_its_agents(client: AsyncClient) -> None:
    first = await add_lineup(client, "judge")
    second = await add_lineup(client, "news", "judge", "filings", model="openrouter:vendor/m:free")
    lineups = (await client.get("/api/lineups")).json()
    assert [lineup["id"] for lineup in lineups] == [second, first]
    assert [(a["position"], a["role"]) for a in lineups[0]["agents"]] == [
        (1, "news"),
        (2, "judge"),
        (3, "filings"),
    ]
    assert lineups[0]["agents"][0]["model"] == "openrouter:vendor/m:free"


async def test_a_lineup_can_be_very_large(client: AsyncClient) -> None:
    await add_lineup(client, *["judge"] * 1500)
    assert len((await client.get("/api/lineups")).json()[0]["agents"]) == 1500


@pytest.mark.parametrize(
    "agents",
    [
        [],
        [{"role": "news", "model": "fake:steady"}],
        [{"role": "boss", "model": "fake:steady"}],
        [{"role": "judge", "model": "steady"}],
        [{"role": "judge", "model": "fake:"}],
        [{"role": "judge", "model": "unknown:model"}],
        [{"role": "judge", "model": "fake:a b"}],
    ],
)
async def test_bad_lineups_are_refused(client: AsyncClient, agents: list[Any]) -> None:
    response = await client.post("/api/lineups", json={"name": "Test", "agents": agents})
    assert response.status_code == 422


async def test_the_providers_are_the_ones_a_lineup_may_name(client: AsyncClient) -> None:
    providers = (await client.get("/api/providers")).json()
    assert {"anthropic", "fake", "openrouter"} <= set(providers)
    for provider in providers:
        await add_lineup(client, "judge", model=f"{provider}:some-model")
    agents = [{"role": "judge", "model": "openai:gpt-9"}]
    refused = await client.post("/api/lineups", json={"name": "Test", "agents": agents})
    assert refused.status_code == 422
