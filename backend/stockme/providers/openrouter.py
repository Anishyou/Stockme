import asyncio
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from typing import Any, Self

import httpx
from pydantic import SecretStr

from stockme.config import Settings
from stockme.providers.base import Offer, Prompt, Provider, ProviderError, Reply

URL = "https://openrouter.ai/api/v1"
PRICES_LAST = 3600.0
PRICES_TIME_LIMIT = 30.0
# Tokens that a chat format adds around the text of a prompt.
FORMAT_TOKENS = 500
FREE = Decimal(0)
MILLION = 1_000_000

REFUSALS = {
    400: "did not accept the request",
    401: "refused the API key",
    402: "has no credit left on this account",
    403: "refused this request",
    404: "has no endpoint for this model at its listed price",
    408: "took too long",
    429: "is limiting the number of requests",
    503: "has no endpoint free for this model",
}


@dataclass(frozen=True)
class Terms:
    """Prices in USD per token and per request, at their highest."""

    prompt: Decimal
    completion: Decimal
    request: Decimal
    max_output_tokens: int | None


class OpenRouter(Provider):
    name = "openrouter"

    def __init__(self, key: SecretStr, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._key = key
        # The caller sets the time limit of a whole call; this one is for the connection.
        self._client = httpx.AsyncClient(
            base_url=URL, timeout=httpx.Timeout(None, connect=10), transport=transport
        )
        self._models: dict[str, Any] = {}
        self._models_read_at: float | None = None
        self._reading_models: asyncio.Task[dict[str, Any]] | None = None

    @classmethod
    def from_settings(cls, settings: Settings) -> Self | None:
        key = settings.openrouter_api_key
        if key is None or not key.get_secret_value().strip():
            return None
        return cls(SecretStr(key.get_secret_value().strip()))

    async def close(self) -> None:
        if self._reading_models:
            self._reading_models.cancel()
        await self._client.aclose()

    async def offer(self, model: str, prompt: Prompt) -> Offer:
        terms = _read_terms(model, (await self._list_models()).get(model))
        # No tokenizer makes more than one token out of a byte.
        text = prompt.system + prompt.user + json.dumps(prompt.schema)
        tokens = len(text.encode()) + FORMAT_TOKENS
        output = _output_limit(prompt, terms)
        return Offer(tokens * terms.prompt + output * terms.completion + terms.request, terms)

    async def ask(self, model: str, prompt: Prompt, offer: Offer) -> Reply:
        terms: Terms = offer.terms
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user},
            ],
            "max_tokens": _output_limit(prompt, terms),
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": prompt.schema_name,
                    "strict": True,
                    "schema": prompt.schema,
                },
            },
            # An account can have web search on by default. Agents may only read
            # the documents of their run, and a search costs extra.
            "plugins": [{"id": "web", "enabled": False}],
            # One model can have several endpoints. This keeps out any that charge
            # more than the offer was based on.
            "provider": {
                "max_price": {
                    "prompt": float(terms.prompt * MILLION),
                    "completion": float(terms.completion * MILLION),
                    "request": float(terms.request),
                }
            },
        }
        headers = {"Authorization": f"Bearer {self._key.get_secret_value()}"}
        try:
            response = await self._client.post("/chat/completions", json=body, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise ProviderError(
                "OpenRouter could not be reached", cost_usd=FREE, retry=True
            ) from None
        except (httpx.LocalProtocolError, UnicodeEncodeError):
            # The first of these repeats the whole key in its message.
            raise ProviderError("The OpenRouter key is not usable", cost_usd=FREE) from None
        except httpx.HTTPError:
            raise ProviderError(
                "The connection to OpenRouter broke off", cost_usd=None, retry=True
            ) from None
        if response.status_code != 200:
            raise _refusal(response)
        return _reply(response)

    async def _list_models(self) -> dict[str, Any]:
        """The price list, at most an hour old. Everybody who waits for it shares one read."""
        now = time.monotonic()
        if self._models_read_at is not None and now - self._models_read_at < PRICES_LAST:
            return self._models
        if self._reading_models is None or self._reading_models.done():
            self._reading_models = asyncio.create_task(self._read_models())
        # Shielded, so that one cancelled agent does not end the read of the others.
        return await asyncio.shield(self._reading_models)

    async def _read_models(self) -> dict[str, Any]:
        try:
            async with asyncio.timeout(PRICES_TIME_LIMIT):
                response = await self._client.get("/models")
            if response.status_code == 200:
                self._models = {model["id"]: model for model in response.json()["data"]}
                self._models_read_at = time.monotonic()
                return self._models
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError):
            pass
        raise ProviderError("OpenRouter did not give its price list", cost_usd=FREE, retry=True)


def _output_limit(prompt: Prompt, terms: Terms) -> int:
    return min(prompt.max_output_tokens, terms.max_output_tokens or prompt.max_output_tokens)


def _read_terms(name: str, model: dict[str, Any] | None) -> Terms:
    """Prices can depend on the time of day and the length of a prompt, so take the highest."""
    if model is None:
        raise ProviderError(f"OpenRouter does not list the model {name}", cost_usd=FREE)
    try:
        pricing = model["pricing"]
        tiers = [pricing, *(pricing.get("overrides") or [])]

        def highest(*names: str) -> Decimal:
            return max(Decimal(tier[name]) for tier in tiers for name in names if tier.get(name))

        # Most large models have a price for web search, but only search on request.
        # Those that also take options for it without any tool, such as Perplexity's,
        # search every time.
        takes_options = "web_search_options" in (model.get("supported_parameters") or [])
        searches = takes_options and Decimal(pricing.get("web_search") or 0) > 0
        # -1 marks a router, which passes on the price of whatever it picks.
        fixed = Decimal(pricing["prompt"]) >= 0 and Decimal(pricing["completion"]) >= 0
        limit = (model.get("top_provider") or {}).get("max_completion_tokens")
        terms = Terms(
            prompt=highest("prompt", "input_cache_write", "input_cache_write_1h"),
            completion=highest("completion", "internal_reasoning"),
            request=Decimal(pricing.get("request") or 0),
            max_output_tokens=limit if isinstance(limit, int) and limit > 0 else None,
        )
    except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation):
        fixed = searches = False
    if searches:
        raise ProviderError(
            f"{name} searches the web by itself, but agents may only read the given documents",
            cost_usd=FREE,
        )
    if not fixed:
        raise ProviderError(
            f"OpenRouter has no fixed price for {name}, so its cost cannot be capped",
            cost_usd=FREE,
        )
    return terms


def _refusal(response: httpx.Response) -> ProviderError:
    status = response.status_code
    wait = _wait(response.headers.get("retry-after"))
    # A 402 with a waiting time only means that too much is in flight.
    retry = status in (408, 429) or status >= 500 or (status == 402 and wait is not None)
    # Refused before any model ran. After any other failure a model may have run.
    unpaid = (400 <= status < 500 and status != 408) or status == 503
    return ProviderError(
        f"OpenRouter {REFUSALS.get(status, 'failed')} (status {status})",
        cost_usd=FREE if unpaid else None,
        retry=retry and response.headers.get("x-should-retry") != "false",
        wait=wait,
    )


def _reply(response: httpx.Response) -> Reply:
    try:
        body = response.json()
        cost = _cost(body.get("usage"))
        choice = (body.get("choices") or [{}])[0]
        error = body.get("error") or choice.get("error")
        content = None if error else choice["message"].get("content")
        searched = not error and _used_the_web(body.get("usage"), choice["message"])
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise ProviderError(
            "OpenRouter sent an answer that cannot be read", cost_usd=None, retry=True
        ) from None
    if error:
        code = error.get("code") if isinstance(error, dict) else None
        final = isinstance(code, int) and 400 <= code < 500 and code not in (408, 429)
        raise ProviderError("The model failed during its answer", cost_usd=cost, retry=not final)
    if searched:
        raise ProviderError(
            "The model searched the web, but agents may only read the given documents",
            cost_usd=cost,
        )
    # A refusal has no content. As empty text it counts as an answer that is not valid.
    return Reply(content if isinstance(content, str) else "", cost)


def _used_the_web(usage: Any, message: dict[str, Any]) -> bool:
    """For models that search although nothing in the price list says so."""
    tools = (usage or {}).get("server_tool_use_details") or {}
    notes = message.get("annotations") or []
    return bool(tools.get("web_search_requests")) or any(
        note.get("type") == "url_citation" for note in notes
    )


def _cost(usage: Any) -> Decimal | None:
    cost = usage.get("cost") if isinstance(usage, dict) else None
    if isinstance(cost, bool) or not isinstance(cost, int | float) or not 0 <= cost < 10_000:
        return None
    return Decimal(str(cost))


def _wait(header: str | None) -> float | None:
    """Retry-After holds either seconds or a date."""
    if header is None:
        return None
    if header.strip().isdecimal():
        return float(header)
    try:
        at = parsedate_to_datetime(header)
    except ValueError:
        return None
    return max(0.0, (at.replace(tzinfo=at.tzinfo or UTC) - datetime.now(UTC)).total_seconds())
