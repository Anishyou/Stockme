import asyncio
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text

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


async def test_the_same_agents_are_the_same_lineup(client: AsyncClient) -> None:
    async def save(name: str, *agents: tuple[str, str]) -> tuple[int, dict[str, Any]]:
        body = {"name": name, "agents": [{"role": r, "model": m} for r, m in agents]}
        response = await client.post("/api/lineups", json=body)
        return response.status_code, response.json()

    news, one, two = ("news", "fake:a"), ("judge", "fake:a"), ("judge", "fake:b")
    status, first = await save("Mine", news, one, two)
    assert status == 201
    assert await save("Another name", news, one, two) == (200, first)
    # Another order, one agent more or less, or another role is another lineup.
    others = [(news, two, one), (news, one), (news, one, two, two), (one, one, two), (two,)]
    ids = {first["id"]}
    for agents in others:
        status, lineup = await save("Mine", *agents)
        assert status == 201, agents
        ids.add(lineup["id"])
    assert len(ids) == len((await client.get("/api/lineups")).json()) == 6


async def test_a_lineup_is_found_behind_more_than_the_page_reads(client: AsyncClient) -> None:
    first = await add_lineup(client, "judge", model="fake:first")
    for number in range(501):
        await add_lineup(client, "judge", model=f"fake:{number}")
    assert await add_lineup(client, "judge", model="fake:first") == first


async def test_two_that_save_the_same_at_once_get_one(client: AsyncClient) -> None:
    ids = await asyncio.gather(*(add_lineup(client, "news", "judge") for _ in range(8)))
    assert len(set(ids)) == 1


async def test_of_lineups_from_before_the_newest_one_is_taken(
    client: AsyncClient, app: FastAPI
) -> None:
    await add_lineup(client, "judge")
    async with app.state.sessions.begin() as session:
        await session.execute(text("INSERT INTO lineups (name) VALUES ('Twin')"))
        await session.execute(
            text(
                "INSERT INTO lineup_agents (lineup_id, position, role, model) "
                "VALUES (2, 1, 'judge', 'fake:steady')"
            )
        )
    assert await add_lineup(client, "judge") == 2


async def test_a_provider_without_a_key_is_not_connected(client: AsyncClient) -> None:
    assert (await client.get("/api/providers/connected")).json() == ["fake"]


async def test_the_providers_are_the_ones_a_lineup_may_name(client: AsyncClient) -> None:
    providers = (await client.get("/api/providers")).json()
    assert {"anthropic", "fake", "openrouter"} <= set(providers)
    for provider in providers:
        await add_lineup(client, "judge", model=f"{provider}:some-model")
    agents = [{"role": "judge", "model": "openai:gpt-9"}]
    refused = await client.post("/api/lineups", json={"name": "Test", "agents": agents})
    assert refused.status_code == 422
