"""What every model provider looks like to the rest of the service.

To add one: write a class like OpenRouter, add its key to Settings and list the
class in stockme/providers/__init__.py.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, ClassVar, Self

from stockme.config import Settings


@dataclass(frozen=True)
class Prompt:
    system: str
    user: str
    schema_name: str
    schema: dict[str, Any]
    max_output_tokens: int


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
    async def offer(self, model: str, prompt: Prompt) -> Offer: ...

    @abstractmethod
    async def ask(self, model: str, prompt: Prompt, offer: Offer) -> Reply:
        """Must not cost more than the offer, even if prices have risen since."""

    async def close(self) -> None:
        return None
