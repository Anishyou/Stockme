"""A model by the name that people use: "opus" or "gpt-5" in place of
"anthropic:claude-opus-5-6". Only models that this service has met, and never a guess."""

import re
from collections.abc import Collection, Iterable

from stockme.chat.lineup import MODEL_EXAMPLES
from stockme.chat.phrases import quote, some
from stockme.chat.understand import Refused
from stockme.models import Role
from stockme.providers import Fake, split_model

FAMILY = (
    "(?:claude|fable|opus|sonnet|haiku|chatgpt|gpt|gemini|gemma|llama|mistral|mixtral|grok|"
    "deepseek|qwen|kimi)"
)
# Not the number in "use opus, 5 judges" or in "opus 5 judges".
AGENTS = rf"(?:{'|'.join(role.value.split('_')[0] for role in Role)}|analyst|agent)"
VERSION = rf"[ -]?\d++(?:[.-]\d++)*+(?!\w|[ -]{AGENTS})"
PLAIN_NAME = re.compile(
    rf"(?<![\w:/.@$-]){FAMILY}(?:[ -](?:{FAMILY}|mini|nano|pro|flash|lite|turbo)\b|{VERSION})*"
    r"(?![\w:/@-])",
    re.IGNORECASE,
)


def in_full(message: str, known: Collection[str], companies: Iterable[str]) -> str:
    """The message with the exact name of each model in it. Raises Refused if none or several of
    the known models fit."""
    taken = {word for name in companies for word in _parts(name)}

    def exact(found: re.Match[str]) -> str:
        parts = _parts(found[0])
        if parts <= taken:
            return found[0]  # A company is called that.
        fits = sorted(model for model in known if _fits(parts, model))
        if len(fits) == 1:
            return fits[0]
        if not fits:
            raise Refused(
                f"I know no model called {quote(found[0])} here. Write it with its provider in "
                f"front, such as {MODEL_EXAMPLES}, or choose it at the agents."
            )
        raise Refused(f"{quote(found[0])} could be {some(fits, 'or')}. Please write it like that.")

    return PLAIN_NAME.sub(exact, message)


def _parts(name: str) -> set[str]:
    return set(re.findall(r"[a-z]+|\d+", name.lower()))


def _fits(parts: set[str], model: str) -> bool:
    provider, name = split_model(model)
    return provider != Fake.name and parts <= _parts(name)
