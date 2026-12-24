import json
import logging
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx
import httpx2
import pytest
from pydantic import SecretStr

from stockme.config import Settings
from stockme.forecasting.prompts import MAX_OUTPUT_TOKENS
from stockme.main import create_app
from stockme.providers import Anthropic, Prompt, ProviderError, Reply, usable_providers
from stockme.providers.anthropic import TARIFFS
from tests.helpers import add_event, start_run

KEY = "sk-ant-very-secret"
MODEL = "claude-opus-5-6"
SMALL = "claude-haiku-5-5"
SCHEMA = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}
PROMPT = Prompt("Be brief.", "Größe?", "claims", SCHEMA, max_output_tokens=1000)
Handler = Callable[[httpx2.Request], httpx2.Response]


def answered(
    text: str | None = "{}", stop: str = "end_turn", usage: Any = None, **changes: Any
) -> httpx2.Response:
    thought = {"type": "thinking", "thinking": "", "signature": "x"}
    body = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": [thought, *([] if text is None else [{"type": "text", "text": text}])],
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": usage or {"input_tokens": 1000, "output_tokens": 100},
        **changes,
    }
    return httpx2.Response(200, json=body)


def provider(answer: Handler, key: str = KEY) -> Anthropic:
    return Anthropic(SecretStr(key), httpx2.MockTransport(answer))


async def ask(answer: Handler, model: str = MODEL, prompt: Prompt = PROMPT) -> Reply:
    asked = provider(answer)
    return await asked.ask(model, prompt, await asked.offer(model, prompt))


async def failure(answer: Handler, **options: Any) -> ProviderError:
    with pytest.raises(ProviderError) as caught:
        await ask(answer, **options)
    assert KEY not in str(caught.value)
    return caught.value


async def test_what_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    # Neither may lead the key, or the request, anywhere else.
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.example")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "another")
    seen: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return answered('{"claims": []}')

    reply = await ask(answer)
    # 1,000 tokens at $4 and 100 at $20 per million.
    assert (reply.text, reply.cost_usd) == ('{"claims": []}', Decimal("0.006"))
    (request,) = seen
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert "x-api-key" not in request.headers
    assert json.loads(request.content) == {
        "model": MODEL,
        "max_tokens": 1000,
        "system": "Be brief.",
        "messages": [{"role": "user", "content": "Größe?"}],
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        "inference_geo": "global",
    }


def test_a_silent_connection_is_kept_open() -> None:
    real = Anthropic(SecretStr(KEY))._client._client._transport
    assert real._pool._socket_options  # type: ignore[attr-defined]


async def test_a_redirect_is_not_followed() -> None:
    hosts = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        hosts.append(request.url.host)
        return httpx2.Response(307, headers={"location": "https://elsewhere.example/"})

    await failure(answer)
    assert hosts == ["api.anthropic.com"]


@pytest.mark.parametrize("model", TARIFFS)
async def test_no_call_costs_more_than_its_offer(model: str) -> None:
    prompt = Prompt("s", "x" * 300_000, "claims", SCHEMA, MAX_OUTPUT_TOKENS)
    # One token for each byte, and all of the output: more is not possible.
    usage = {"input_tokens": prompt.size, "output_tokens": MAX_OUTPUT_TOKENS}
    asked = provider(lambda _: answered(usage=usage))
    offer = await asked.offer(model, prompt)
    cost = (await asked.ask(model, prompt, offer)).cost_usd
    assert cost is not None
    assert 0 < cost <= offer.ceiling_usd


@pytest.mark.parametrize(("tokens", "cost"), [(100_000, "0.0105"), (100_001, "0.0525005")])
async def test_a_long_prompt_costs_more_on_a_small_model(tokens: int, cost: str) -> None:
    usage = {"input_tokens": tokens, "output_tokens": 1000}
    assert (await ask(lambda _: answered(usage=usage), SMALL)).cost_usd == Decimal(cost)


@pytest.mark.parametrize(
    "usage",
    [
        {"input_tokens": 10},
        {"input_tokens": -1, "output_tokens": 1},
        {"input_tokens": "many", "output_tokens": 1},
        # Nothing asks for a cache, so its price is not known here.
        {"input_tokens": 1, "output_tokens": 1, "cache_read_input_tokens": 5},
    ],
)
async def test_a_cost_that_cannot_be_worked_out_is_unknown(usage: dict[str, Any]) -> None:
    assert (await ask(lambda _: answered(usage=usage))).cost_usd is None


async def test_a_model_without_a_known_price_is_not_called() -> None:
    error = await failure(lambda _: pytest.fail("must not be called"), model="claude-new")
    assert "No price is known for the Anthropic model claude-new" in str(error)
    assert (error.retry, error.cost_usd) == (False, 0)


@pytest.mark.parametrize(
    ("stop", "retry", "says"),
    [
        ("refusal", False, "declined"),
        ("model_context_window_exceeded", False, "too long"),
    ],
)
async def test_an_answer_that_does_not_count_is_still_paid(
    stop: str, retry: bool, says: str
) -> None:
    error = await failure(lambda _: answered(stop=stop))
    assert (error.retry, error.cost_usd) == (retry, Decimal("0.006"))
    assert says in str(error)


async def test_an_answer_that_is_not_valid_is_left_to_the_caller() -> None:
    unfit = await ask(lambda _: answered("{}", "schema_enforcement_failed"))
    assert (unfit.text, unfit.cost_usd) == ("", Decimal("0.006"))
    assert (await ask(lambda _: answered('{"cla', "max_tokens"))).text == '{"cla'
    assert (await ask(lambda _: answered(None, "max_tokens"))).text == ""


@pytest.mark.parametrize(
    ("status", "retry", "cost"),
    [
        (400, False, Decimal(0)),
        (401, False, Decimal(0)),
        (402, False, Decimal(0)),
        (403, False, Decimal(0)),
        (404, False, Decimal(0)),
        (413, False, Decimal(0)),
        (429, True, Decimal(0)),
        (529, True, Decimal(0)),
        # A model may have worked on these, so their price is not known.
        (408, True, None),
        (500, True, None),
        (504, True, None),
    ],
)
async def test_refusals(status: int, retry: bool, cost: Decimal | None) -> None:
    calls = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        body = {"type": "error", "error": {"type": "x", "message": f"Bad key {KEY}"}}
        return httpx2.Response(status, json=body, headers={"retry-after": "7"})

    error = await failure(answer)
    assert (error.retry, error.cost_usd, error.wait) == (retry, cost, 7)
    assert f"(status {status})" in str(error)
    assert len(calls) == 1  # Trying again is the work of the caller, who counts the money.


async def test_anthropic_can_say_that_trying_again_is_no_use() -> None:
    headers = {"x-should-retry": "false"}
    assert not (await failure(lambda _: httpx2.Response(500, headers=headers))).retry


@pytest.mark.parametrize("body", ["<html>", "[]", "{}", '{"content": 5}'])
async def test_an_answer_that_cannot_be_read(body: str) -> None:
    headers = {"content-type": "application/json"}
    error = await failure(lambda _: httpx2.Response(200, text=body, headers=headers))
    assert (error.retry, error.cost_usd) == (True, None)


def failing(error: Exception) -> Handler:
    def answer(_: httpx2.Request) -> httpx2.Response:
        raise error

    return answer


async def test_broken_connections() -> None:
    never_sent = await failure(failing(httpx2.ConnectError(KEY)))
    assert (never_sent.retry, never_sent.cost_usd) == (True, 0)
    cut_off = await failure(failing(httpx2.ReadError(KEY)))
    assert (cut_off.retry, cut_off.cost_usd) == (True, None)


async def test_the_key_stays_out_of_logs_and_errors(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        await ask(lambda _: answered())
        await failure(lambda _: httpx2.Response(401, text=KEY))
        for strange in (f"{KEY}ü", f"{KEY}\n{KEY}"):
            asked = provider(lambda _: pytest.fail("must not be called"), key=strange)
            with pytest.raises(ProviderError, match="not usable") as caught:
                await asked.ask(MODEL, PROMPT, await asked.offer(MODEL, PROMPT))
            assert (caught.value.retry, caught.value.cost_usd) == (False, 0)
            logging.getLogger().error("It failed", exc_info=caught.value)
    assert KEY not in caplog.text


async def test_a_whole_run_through_anthropic(settings: Settings) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        schema = json.loads(request.content)["output_config"]["format"]["schema"]
        if "claims" in schema["properties"]:
            return answered('{"claims": [{"text": "Up.", "document": "D1"}]}')
        chances = {"yes": 0.7, "no": 0.3}
        return answered(json.dumps({"reason": "x", "eps_beat": chances, "beats_index": chances}))

    app = create_app(settings, {"anthropic": provider(answer)})
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://localhost"
        ) as client,
    ):
        event_id = await add_event(client)
        await client.put("/api/budget", json={"limit_usd": "10"})
        run = await start_run(client, event_id, "news", "judge", model=f"anthropic:{MODEL}")
        await app.state.runner.wait(run["id"])
        shown = (await client.get(f"/api/runs/{run['id']}")).json()
    assert shown["status"] == "done"
    assert Decimal(shown["spent_usd"]) == Decimal("0.012")
    assert KEY not in json.dumps(shown)


def test_a_provider_is_usable_once_its_key_is_set() -> None:
    assert usable_providers(Settings(anthropic_api_key=SecretStr(" "))).keys() == {"fake"}
    both = usable_providers(Settings(anthropic_api_key=SecretStr(KEY)))
    assert both.keys() == {"anthropic", "fake"}
