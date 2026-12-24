"""No test can reach the internet, however little of it is replaced. See conftest.py."""

import asyncio
import socket
from typing import Any

import httpx
import httpx2
import pytest
from pydantic import SecretStr

from stockme.providers import Anthropic, Prompt, ProviderError

PROMPT = Prompt("Be brief.", "Say yes.", "answer", {"type": "object", "properties": {}}, 100)


@pytest.fixture(params=["straight", "through a proxy"], autouse=True)
def way_out(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    if request.param != "straight":
        monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")


async def test_the_real_paid_provider_cannot_call() -> None:
    provider = Anthropic(SecretStr("made-up"))
    offer = await provider.offer("claude-haiku-5-5", PROMPT)
    with pytest.raises(ProviderError) as refused:
        await provider.ask("claude-haiku-5-5", PROMPT, offer)
    seen: BaseException | None = refused.value
    while seen and not isinstance(seen, AssertionError):
        seen = seen.__cause__ or seen.__context__
    assert str(seen) == "A test tried to reach api.anthropic.com"
    await provider.close()


@pytest.mark.parametrize("library", [httpx, httpx2])
async def test_neither_library_gets_out(library: Any) -> None:
    async with library.AsyncClient() as client:
        with pytest.raises(AssertionError, match=r"tried to reach example\.com"):
            await client.get("https://example.com")
    with (
        library.Client() as client,
        pytest.raises(AssertionError, match=r"tried to reach example\.com"),
    ):
        client.get("https://example.com")


async def test_nothing_below_them_does() -> None:
    with pytest.raises(AssertionError, match="connect to"):
        await asyncio.open_connection("127.0.0.1", 9)
    with socket.socket() as plain, pytest.raises(AssertionError, match="connect to"):
        plain.connect(("192.0.2.1", 443))
