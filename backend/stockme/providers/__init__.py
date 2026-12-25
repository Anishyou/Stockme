from collections.abc import Mapping

from stockme.config import Settings
from stockme.providers.anthropic import Anthropic
from stockme.providers.base import Offer, Prices, Prompt, Provider, ProviderError, Rate, Reply
from stockme.providers.fake import Fake
from stockme.providers.openrouter import OpenRouter

PROVIDERS: tuple[type[Provider], ...] = (Anthropic, OpenRouter, Fake)

Providers = Mapping[str, Provider]


def split_model(model: str) -> tuple[str, str]:
    """'openrouter:vendor/model:free' is the model 'vendor/model:free' at 'openrouter'."""
    provider, _, name = model.partition(":")
    return provider, name


def is_fake(model: str) -> bool:
    return split_model(model)[0] == Fake.name


def usable_providers(settings: Settings) -> dict[str, Provider]:
    """Those whose key is set."""
    found = {kind.name: kind.from_settings(settings) for kind in PROVIDERS}
    return {name: provider for name, provider in found.items() if provider is not None}


__all__ = [
    "PROVIDERS",
    "Anthropic",
    "Fake",
    "Offer",
    "OpenRouter",
    "Prices",
    "Prompt",
    "Provider",
    "ProviderError",
    "Providers",
    "Rate",
    "Reply",
    "is_fake",
    "split_model",
    "usable_providers",
]
