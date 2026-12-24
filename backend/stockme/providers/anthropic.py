from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, Self

import anthropic
import httpx2
from anthropic.types import Message, Usage
from pydantic import SecretStr

from stockme.config import Settings
from stockme.providers.base import Offer, Prices, Prompt, Provider, ProviderError, Rate, Reply
from stockme.retries import retry_after

# Written out, so that ANTHROPIC_BASE_URL cannot send the key anywhere else.
URL = "https://api.anthropic.com"
FREE = Decimal(0)
MILLION = 1_000_000
MAX_OUTPUT_TOKENS = 128_000
# Of an answer with its thinking, which is on for every model. Not measured yet: it is half of the
# most that an agent may write, so that an estimate is rather too high.
USUAL_OUTPUT_TOKENS = 4000
# The same for all models. Their defaults differ, and with them cost and comparability.
EFFORT: Literal["medium"] = "medium"

REFUSALS = {
    400: "did not accept the request, or a spend limit is reached",
    401: "refused the API key",
    402: "has a problem with the payment of this account",
    403: "refused this request: the key may not do that, or the network here blocks it",
    404: "does not know this model, or this key may not use it",
    413: "refused the request as too large",
    429: "is limiting the number of requests, or a spend limit is reached",
    529: "is overloaded",
}


def _rate(prompt: str, completion: str) -> Rate:
    """From USD per million tokens, as in Anthropic's price list."""
    return Rate(Decimal(prompt) / MILLION, Decimal(completion) / MILLION)


@dataclass(frozen=True)
class Tariff:
    usual: Rate
    # Some models cost more, in and out, if the prompt is longer than this.
    long_prompt: int | None = None
    long: Rate | None = None

    @property
    def highest(self) -> Rate:
        return self.long or self.usual

    def rate(self, prompt_tokens: int) -> Rate:
        is_long = self.long_prompt is not None and prompt_tokens > self.long_prompt
        return self.highest if is_long else self.usual


# The API does not tell its prices. These are from platform.claude.com/docs/en/about-claude/pricing
# on 24 December 2026. A model that is not in here cannot run, since its cost could not be capped.
TARIFFS = {
    "claude-fable-5-2": Tariff(_rate("8", "40")),
    "claude-fable-5-1": Tariff(_rate("10", "50")),
    "claude-fable-5": Tariff(_rate("10", "50")),
    "claude-opus-5-6": Tariff(_rate("4", "20")),
    "claude-opus-5-5": Tariff(_rate("4", "20")),
    "claude-opus-5": Tariff(_rate("5", "25")),
    "claude-opus-4-8": Tariff(_rate("5", "25")),
    "claude-sonnet-5-6": Tariff(_rate("2", "10")),
    "claude-sonnet-5-5": Tariff(_rate("2", "10")),
    "claude-sonnet-5": Tariff(_rate("2", "10")),
    "claude-haiku-5-5": Tariff(_rate("0.10", "0.50"), 100_000, _rate("0.50", "2.50")),
}


class Anthropic(Provider):
    name = "anthropic"

    def __init__(self, key: SecretStr, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        # A redirect could carry the key to another host. Only a test names a transport: even None
        # would switch off the library's own, which keeps a silent connection open while a model
        # thinks.
        if transport is None:
            client = anthropic.DefaultAsyncHttpxClient(follow_redirects=False)
        else:
            client = anthropic.DefaultAsyncHttpxClient(follow_redirects=False, transport=transport)
        # Otherwise the library would write the whole key into its log for debugging.
        self._key_usable = key.get_secret_value().isascii() and key.get_secret_value().isprintable()
        self._client = anthropic.AsyncAnthropic(
            api_key=key.get_secret_value(),
            base_url=URL,
            # The caller sets the time limit of a whole call, and tries again by itself:
            # every try has to be written down and paid for.
            timeout=anthropic.Timeout(None, connect=10),
            max_retries=0,
            http_client=client,
        )

    @classmethod
    def from_settings(cls, settings: Settings) -> Self | None:
        key = settings.anthropic_api_key
        if key is None or not key.get_secret_value().strip():
            return None
        return cls(SecretStr(key.get_secret_value().strip()))

    async def close(self) -> None:
        await self._client.close()

    async def prices(self, model: str) -> Prices:
        tariff = _tariff(model)
        return Prices(tariff.usual, tariff.highest, MAX_OUTPUT_TOKENS, USUAL_OUTPUT_TOKENS)

    async def offer(self, model: str, prompt: Prompt) -> Offer:
        prices = await self.prices(model)
        return Offer(prices.ceiling(prompt.size, prompt.max_output_tokens), prices)

    async def ask(self, model: str, prompt: Prompt, offer: Offer) -> Reply:
        if not self._key_usable:
            raise ProviderError("The Anthropic key is not usable", cost_usd=FREE)
        prices: Prices = offer.terms
        try:
            message = await self._client.messages.create(
                model=model,
                max_tokens=prices.output_limit(prompt.max_output_tokens),
                system=prompt.system,
                messages=[{"role": "user", "content": prompt.user}],
                thinking={"type": "adaptive"},
                output_config={
                    "effort": EFFORT,
                    "format": {"type": "json_schema", "schema": prompt.schema},
                },
                inference_geo="global",  # Another one costs extra.
            )
        except anthropic.APIStatusError as error:
            raise _refusal(error) from None
        except anthropic.APIConnectionError as error:
            if isinstance(error.__cause__, httpx2.ConnectError | httpx2.ConnectTimeout):
                raise ProviderError(
                    "Anthropic could not be reached", cost_usd=FREE, retry=True
                ) from None
            raise ProviderError(
                "The connection to Anthropic broke off", cost_usd=None, retry=True
            ) from None
        except (anthropic.APIError, ValueError):
            raise ProviderError(
                "Anthropic sent an answer that cannot be read", cost_usd=None, retry=True
            ) from None
        return _reply(model, message)


def _tariff(model: str) -> Tariff:
    if model not in TARIFFS:
        raise ProviderError(
            f"No price is known for the Anthropic model {model}, so its cost cannot be capped",
            cost_usd=FREE,
        )
    return TARIFFS[model]


def _refusal(error: anthropic.APIStatusError) -> ProviderError:
    status = error.status_code
    headers = error.response.headers
    retry = status in (408, 409, 429) or status >= 500
    # Refused before any model ran. After any other failure a model may have run.
    unpaid = (400 <= status < 500 and status != 408) or status == 529
    return ProviderError(
        f"Anthropic {REFUSALS.get(status, 'failed')} (status {status})",
        cost_usd=FREE if unpaid else None,
        retry=retry and headers.get("x-should-retry") != "false",
        wait=retry_after(headers.get("retry-after")),
    )


def _reply(model: str, message: Message) -> Reply:
    cost = None
    try:
        cost = _cost(model, message.usage)
        stop = message.stop_reason
        texts = [block.text for block in message.content if block.type == "text"]
    except (AttributeError, TypeError):
        raise ProviderError(
            "Anthropic sent an answer that cannot be read", cost_usd=cost, retry=True
        ) from None
    if stop == "refusal":
        raise ProviderError("The model declined to answer this", cost_usd=cost)
    if stop == "model_context_window_exceeded":
        raise ProviderError("The material is too long for this model", cost_usd=cost)
    # Without text it counts as an answer that is not valid. The same goes for one that is cut
    # off at the limit, and for one that Anthropic itself found not to fit the schema.
    fits = texts and stop != "schema_enforcement_failed"
    return Reply(texts[-1] if fits else "", cost)


def _cost(model: str, usage: Usage | Any) -> Decimal | None:
    """Anthropic only tells the tokens. Thinking is part of the output."""
    try:
        cached = (usage.cache_creation_input_tokens or 0) + (usage.cache_read_input_tokens or 0)
        numbers = (usage.input_tokens, usage.output_tokens, cached)
        if any(type(number) is not int or number < 0 for number in numbers):
            return None
        # Nothing here asks for a cache, which has prices of its own.
        if cached:
            return None
        return _tariff(model).rate(usage.input_tokens).cost(usage.input_tokens, usage.output_tokens)
    except (AttributeError, TypeError):
        return None
