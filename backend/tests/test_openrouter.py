import asyncio
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from email.utils import format_datetime
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from stockme.config import Settings
from stockme.main import create_app
from stockme.providers import Offer, OpenRouter, Prompt, ProviderError, Reply, usable_providers
from tests.helpers import add_event, start_run

KEY = "sk-or-very-secret"
MODEL = "vendor/model"
PROMPT = Prompt("Be brief.", "Größe?", "claims", {"type": "object"}, max_output_tokens=1000)
Handler = Callable[[httpx.Request], httpx.Response]


def listed(**pricing: Any) -> dict[str, Any]:
    return {"id": MODEL, "pricing": {"prompt": "0.000001", "completion": "0.000002", **pricing}}


def answered(content: Any = "{}", **changes: Any) -> httpx.Response:
    body = {"choices": [{"message": {"content": content}}], "usage": {"cost": 0.0123}, **changes}
    return httpx.Response(200, json=body)


def openrouter(answer: Handler, model: dict[str, Any] | None = None, key: str = KEY) -> OpenRouter:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [model or listed()]})
        return answer(request)

    return OpenRouter(SecretStr(key), httpx.MockTransport(handle))


async def ask(provider: OpenRouter) -> Reply:
    return await provider.ask(MODEL, PROMPT, await provider.offer(MODEL, PROMPT))


async def failure(answer: Handler, **options: Any) -> ProviderError:
    with pytest.raises(ProviderError) as caught:
        await ask(openrouter(answer, **options))
    assert KEY not in str(caught.value)
    return caught.value


async def test_a_request_asks_for_the_schema_and_caps_the_price() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answered('{"claims": []}')

    # The price depends on the hour here, so the dearer one has to count.
    model = listed(request="0.001", overrides=[{"utc_start": 800, "completion": "0.000008"}])
    provider = openrouter(answer, model)
    reply = await ask(provider)
    assert (reply.text, reply.cost_usd) == ('{"claims": []}', Decimal("0.0123"))

    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "https://openrouter.ai/api/v1/chat/completions"
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert body["response_format"]["json_schema"] == {
        "name": "claims",
        "strict": True,
        "schema": {"type": "object"},
    }
    assert body["provider"]["max_price"] == {"prompt": 1.0, "completion": 8.0, "request": 0.001}
    assert "tools" not in body

    # At least one token for each byte, the full output, and the fee.
    text = len("Be brief.Größe?".encode())
    lowest = text * Decimal("0.000001") + 1000 * Decimal("0.000008") + Decimal("0.001")
    assert (await provider.offer(MODEL, PROMPT)).ceiling_usd >= lowest


async def test_no_endpoint_may_charge_more_than_the_offer_counted_on() -> None:
    caps = []

    def answer(request: httpx.Request) -> httpx.Response:
        caps.append(json.loads(request.content)["provider"]["max_price"])
        return answered()

    model = listed(input_cache_write="0.000004", internal_reasoning="0.00009")
    await ask(openrouter(answer, model))
    assert (caps[0]["prompt"], caps[0]["completion"]) == (4.0, 90.0)


async def test_the_output_limit_follows_the_model() -> None:
    limits: list[int] = []

    def answer(request: httpx.Request) -> httpx.Response:
        limits.append(json.loads(request.content)["max_tokens"])
        return answered()

    small = {**listed(), "top_provider": {"max_completion_tokens": 400}}
    await ask(openrouter(answer, small))
    await ask(openrouter(answer))
    assert limits == [400, 1000]


@pytest.mark.parametrize("status", [200, 500])
async def test_agents_that_wait_for_prices_share_one_read(status: int) -> None:
    reads = 0

    async def handle(request: httpx.Request) -> httpx.Response:
        nonlocal reads
        reads += 1
        await asyncio.sleep(0.01)
        return httpx.Response(status, json={"data": [listed()]})

    provider = OpenRouter(SecretStr(KEY), httpx.MockTransport(handle))
    waiting = [asyncio.create_task(provider.offer(MODEL, PROMPT)) for _ in range(20)]
    await asyncio.sleep(0)
    waiting[0].cancel()  # The others still get their answer.
    results = await asyncio.gather(*waiting, return_exceptions=True)
    assert isinstance(results[0], asyncio.CancelledError)
    expected = Offer if status == 200 else ProviderError
    assert all(isinstance(result, expected) for result in results[1:])
    assert reads == 1


async def test_a_price_rise_does_not_lift_the_cap_of_a_reserved_call() -> None:
    price, caps = "0.000002", []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [listed(completion=price)]})
        caps.append(json.loads(request.content)["provider"]["max_price"]["completion"])
        return answered()

    provider = OpenRouter(SecretStr(KEY), httpx.MockTransport(handle))
    offer = await provider.offer(MODEL, PROMPT)
    price, provider._models_read_at = "0.00002", None
    assert (await provider.offer(MODEL, PROMPT)).ceiling_usd > offer.ceiling_usd
    await provider.ask(MODEL, PROMPT, offer)
    assert caps == [2.0]


async def test_web_search_is_switched_off() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["plugins"] == [{"id": "web", "enabled": False}]
        return answered()

    await ask(openrouter(answer))


async def test_a_model_that_always_searches_is_refused() -> None:
    # As OpenRouter lists perplexity/sonar.
    searcher = {**listed(web_search="0.005"), "supported_parameters": ["web_search_options"]}
    error = await failure(lambda _: pytest.fail("must not be called"), model=searcher)
    assert "searches the web" in str(error)
    assert error.cost_usd == 0


async def test_a_price_for_web_search_alone_does_not_rule_a_model_out() -> None:
    # As OpenRouter lists current models of Anthropic, OpenAI and Google. They
    # only search when a request asks for it, which ours never does.
    able = {**listed(web_search="0.01"), "supported_parameters": ["tools", "response_format"]}
    assert (await ask(openrouter(lambda _: answered("{}"), able))).text == "{}"


@pytest.mark.parametrize(
    "trace",
    [
        {"usage": {"cost": 0.02, "server_tool_use_details": {"web_search_requests": 1}}},
        {
            "usage": {"cost": 0.02},
            "choices": [{"message": {"content": "{}", "annotations": [{"type": "url_citation"}]}}],
        },
    ],
)
async def test_an_answer_that_used_the_web_does_not_count(trace: dict[str, Any]) -> None:
    error = await failure(lambda _: answered(**trace))
    assert "searched the web" in str(error)
    assert (error.retry, error.cost_usd) == (False, Decimal("0.02"))


@pytest.mark.parametrize(
    "model",
    [
        listed(prompt="-1", completion="-1"),
        listed(prompt="cheap"),
        {"id": MODEL},
        {"id": "vendor/other"},
    ],
)
async def test_a_model_without_a_fixed_price_is_not_called(model: dict[str, Any]) -> None:
    error = await failure(lambda _: pytest.fail("must not be called"), model=model)
    assert error.cost_usd == 0
    assert not error.retry


@pytest.mark.parametrize(
    ("status", "retry", "cost"),
    [
        (400, False, Decimal(0)),
        (401, False, Decimal(0)),
        (402, False, Decimal(0)),
        (404, False, Decimal(0)),
        (429, True, Decimal(0)),
        (503, True, Decimal(0)),
        # A model may have worked on these, so their price is not known.
        (408, True, None),
        (500, True, None),
        (502, True, None),
        (524, True, None),
    ],
)
async def test_refusals(status: int, retry: bool, cost: Decimal | None) -> None:
    body = {"error": {"code": status, "message": f"Bad key {KEY}"}}
    error = await failure(lambda _: httpx.Response(status, json=body))
    assert (error.retry, error.cost_usd) == (retry, cost)


async def test_retry_after_is_read_in_both_forms() -> None:
    def limited(value: str) -> Handler:
        return lambda _: httpx.Response(429, headers={"retry-after": value})

    assert (await failure(limited("7"))).wait == 7
    date = format_datetime(datetime.now(UTC) + timedelta(seconds=30), usegmt=True)
    assert (await failure(limited(date))).wait == pytest.approx(30, abs=3)
    assert (await failure(limited("soon"))).wait is None


@pytest.mark.parametrize(
    ("body", "retry", "cost"),
    [
        ({"error": {"code": 502, "message": KEY}}, True, None),
        ({"error": {"code": 400, "message": KEY}}, False, None),
        ({"error": {"code": 502}, "usage": {"cost": 0.5}}, True, Decimal("0.5")),
        ({"choices": [{"error": {"code": 502}, "finish_reason": "error"}]}, True, None),
        ({"choices": []}, True, None),
        ([], True, None),
    ],
)
async def test_an_error_inside_a_good_status(body: Any, retry: bool, cost: Any) -> None:
    error = await failure(lambda _: httpx.Response(200, json=body))
    assert (error.retry, error.cost_usd) == (retry, cost)


async def test_a_page_instead_of_json_is_an_error() -> None:
    assert (await failure(lambda _: httpx.Response(200, text="<html>"))).cost_usd is None


@pytest.mark.parametrize(
    ("cost", "read"), [(0, Decimal(0)), (1.5e-07, Decimal("1.5e-07")), (None, None), (-1, None)]
)
async def test_cost_is_taken_only_if_it_makes_sense(cost: Any, read: Decimal | None) -> None:
    provider = openrouter(lambda _: answered(usage={"cost": cost}))
    assert (await ask(provider)).cost_usd == read


async def test_an_answer_without_text_is_left_to_the_caller() -> None:
    assert (await ask(openrouter(lambda _: answered(None)))).text == ""


def failing(error: Exception) -> Handler:
    def answer(_: httpx.Request) -> httpx.Response:
        raise error

    return answer


async def test_broken_connections() -> None:
    never_sent = await failure(failing(httpx.ConnectError(KEY)))
    assert (never_sent.retry, never_sent.cost_usd) == (True, 0)
    cut_off = await failure(failing(httpx.ReadError(KEY)))
    assert (cut_off.retry, cut_off.cost_usd) == (True, None)


async def test_the_key_stays_out_of_logs_and_errors(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        await ask(openrouter(lambda _: answered()))
        # What httpx really says when a key holds a line break.
        quoting = httpx.LocalProtocolError(f"Illegal header value b'Bearer {KEY}'")
        error = await failure(failing(quoting))
        logging.getLogger().error("It failed", exc_info=error)
    assert not error.retry
    assert KEY not in caplog.text


async def test_a_whole_run_through_openrouter(settings: Settings) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        schema = json.loads(request.content)["response_format"]["json_schema"]
        if schema["name"] == "claims":
            return answered('{"claims": [{"text": "Up.", "document": "D1"}]}')
        if b"Up." in request.content and b"bull" not in request.content:
            return answered('{"reason": "x", "eps_beat": {"yes": 1, "no": 1}, "beats_index": null}')
        return httpx.Response(401, json={"error": {"code": 401, "message": f"Bad key {KEY}"}})

    app = create_app(settings, {"openrouter": openrouter(answer)})
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://localhost"
        ) as client,
    ):
        await client.put("/api/budget", json={"limit_usd": "10"})
        event_id = await add_event(client)
        model = f"openrouter:{MODEL}"
        shown = []
        for roles in (["news", "judge"], ["bull", "judge"]):
            run = await start_run(client, event_id, *roles, model=model)
            await app.state.runner.wait(run["id"])
            shown.append((await client.get(f"/api/runs/{run['id']}")).json())
    unusable, refused = shown
    # Two answers without the second question, each of them paid for.
    assert unusable["agents"][1]["calls"] == 2
    assert Decimal(unusable["spent_usd"]) == Decimal("0.0369")
    assert "refused the API key" in refused["error"]
    assert KEY not in json.dumps(shown)


def test_a_provider_is_usable_once_its_key_is_set() -> None:
    assert usable_providers(Settings(openrouter_api_key=None)).keys() == {"fake"}
    assert usable_providers(Settings(openrouter_api_key=SecretStr(" "))).keys() == {"fake"}
    both = usable_providers(Settings(openrouter_api_key=SecretStr(KEY)))
    assert both.keys() == {"fake", "openrouter"}
