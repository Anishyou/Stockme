"""What every model provider looks like to the rest of the service.

To add one: write a class like OpenRouter, add its key to Settings and list the
class in stockme/providers/__init__.py.
"""

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, ClassVar, Self

from stockme.config import Settings

# Tokens that a chat format adds around the text of a prompt.
FORMAT_TOKENS = 500


@dataclass(frozen=True)
class Prompt:
    system: str
    user: str
    schema_name: str
    schema: dict[str, Any]
    max_output_tokens: int

    @property
    def size(self) -> int:
        """In bytes, with everything that a model gets to read."""
        return len((self.system + self.user + json.dumps(self.schema)).encode())


@dataclass(frozen=True)
class Rate:
    """USD per token and per request."""

    prompt: Decimal = Decimal(0)
    completion: Decimal = Decimal(0)
    request: Decimal = Decimal(0)

    def cost(self, prompt_tokens: int, output_tokens: int) -> Decimal:
        return prompt_tokens * self.prompt + output_tokens * self.completion + self.request


@dataclass(frozen=True)
class Prices:
    """What a model costs. Offers rely on the highest rate, estimates also on the usual one."""

    usual: Rate = Rate()
    highest: Rate = Rate()
    max_output_tokens: int | None = None  # The model's own limit, if it has one.
    # What a model that thinks usually writes for one answer, together with its thinking, which
    # is paid like the answer. None: not known to think.
    thinking_output_tokens: int | None = None

    def output_limit(self, wanted: int) -> int:
        return min(wanted, self.max_output_tokens or wanted)

    def ceiling(self, prompt_bytes: int, max_output_tokens: int) -> Decimal:
        """The most that one call can cost. No tokenizer makes more than one token of a byte."""
        return self.highest.cost(prompt_bytes + FORMAT_TOKENS, self.output_limit(max_output_tokens))


@dataclass(frozen=True)
class Offer:
    """What one call can cost at most, in USD. The budget relies on it."""

    ceiling_usd: Decimal
    # Whatever the provider needs to hold the call to that, such as its prices.
    terms: Any = None


@dataclass(frozen=True)
class Reply:
    text: str
    cost_usd: Decimal | None  # None: the provider did not say.


class ProviderError(Exception):
    """A call without an answer.

    The message is stored and shown, so it never repeats what the provider wrote:
    that could contain a key. A cost of None means that it is not known whether
    the call was charged.
    """

    def __init__(
        self,
        message: str,
        *,
        cost_usd: Decimal | None,
        retry: bool = False,
        wait: float | None = None,
    ) -> None:
        super().__init__(message)
        self.cost_usd = cost_usd
        self.retry = retry
        self.wait = wait


class Provider(ABC):
    """Sends one request at a time. Retries, time limits and budgets are the caller's work."""

    name: ClassVar[str]
    # True only if no call can ever cost anything. Then the monthly budget does not apply.
    free: ClassVar[bool] = False

    @classmethod
    @abstractmethod
    def from_settings(cls, settings: Settings) -> Self | None:
        """None when the key is missing."""

    @abstractmethod
    async def prices(self, model: str) -> Prices:
        """For estimates before a run. Free, like an offer, and refuses the same models."""

    @abstractmethod
    async def offer(self, model: str, prompt: Prompt) -> Offer: ...

    @abstractmethod
    async def ask(self, model: str, prompt: Prompt, offer: Offer) -> Reply:
        """Must not cost more than the offer, even if prices have risen since."""

    async def close(self) -> None:
        return None
