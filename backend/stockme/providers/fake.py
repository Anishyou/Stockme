import hashlib
import json
from decimal import Decimal
from typing import Any, Self

from stockme.config import Settings
from stockme.providers.base import Offer, Prices, Prompt, Provider, Reply


class Fake(Provider):
    """Free answers that fit the schema. The same model name always gives the same answer."""

    name = "fake"
    free = True

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        return cls()

    async def prices(self, model: str) -> Prices:
        return Prices()

    async def offer(self, model: str, prompt: Prompt) -> Offer:
        return Offer(Decimal(0))

    async def ask(self, model: str, prompt: Prompt, offer: Offer) -> Reply:
        return Reply(json.dumps(_fill(prompt.schema, model)), Decimal(0))


def _fill(schema: dict[str, Any], seed: str) -> Any:
    """An answer for the kinds of schema that prompts.py uses."""
    if schema["type"] == "object":
        properties = schema["properties"]
        if set(properties) == {"yes", "no"}:
            yes = 20 + int(hashlib.sha256(seed.encode()).hexdigest(), 16) % 61
            return {"yes": yes / 100, "no": (100 - yes) / 100}
        return {key: _fill(value, f"{seed}/{key}") for key, value in properties.items()}
    if schema["type"] == "array":
        return [_fill(schema["items"], seed)]
    if "enum" in schema:
        return schema["enum"][0]
    return "Written by the fake provider."
