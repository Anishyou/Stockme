"""A model by the name that people use: "opus" or "gpt-5" in place of
"anthropic:claude-opus-5-6". Only models that this service has met, and never a guess."""

import re
from collections.abc import Collection, Iterable
from itertools import dropwhile, takewhile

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


LONG = 4  # digits. So many are a day or a year, as in "gpt-4-0613".


def in_full(message: str, known: Collection[str], companies: Iterable[str]) -> str:
    """The message with the exact name of each model in it. Raises Refused if none or several of
    the known models fit."""
    taken = {part for name in companies for part in _parts(name)}

    def exact(found: re.Match[str]) -> str:
        named = _parts(found[0])
        if set(named) <= taken:
            return found[0]  # A company is called that.
        of_that_name = sorted(model for model in known if _fits(named, model, any_version=True))
        fits = [model for model in of_that_name if _fits(named, model)]
        if len(fits) == 1:
            return fits[0]
        if not fits:
            real = sorted(model for model in known if split_model(model)[0] != Fake.name)
            others = f", only {some(of_that_name or real)}" if real else ""
            raise Refused(
                f"I know no model called {quote(found[0])} here{others}. Write it with its "
                f"provider in front, such as {MODEL_EXAMPLES}, or choose it at the agents."
            )
        # In quotes, because the page shows other names in plain words.
        exactly = some([quote(model) for model in fits], "or")
        raise Refused(f"{quote(found[0])} could be {exactly}. Please write it like that.")

    return PLAIN_NAME.sub(exact, message)


def _parts(name: str) -> list[str]:
    """The 4o of gpt-4o and the 70b of a size are words, and no version 4 or 70."""
    return re.findall(r"\d+[a-z]\w*|[a-z]+|\d+", name.lower())


def _words(parts: list[str]) -> set[str]:
    return {part for part in parts if not part.isdecimal()}


def _numbers(parts: Iterable[str]) -> tuple[int, ...]:
    return tuple(int(part) for part in parts if part.isdecimal())


def _version(parts: list[str]) -> tuple[int, ...]:
    """(4, 1) of "claude-opus-4-1-20250805": nobody has to say the day of an edition."""
    behind = dropwhile(lambda part: not part.isdecimal(), parts)
    return _numbers(takewhile(lambda part: part.isdecimal() and len(part) < LONG, behind))


def _fits(named: list[str], model: str, *, any_version: bool = False) -> bool:
    """Without a number, any version will do. With one it has to be exactly that: 5 is not 5.6."""
    provider, name = split_model(model)
    known = _parts(name)
    return (
        provider != Fake.name
        and _words(named) <= _words(known)
        and (any_version or _numbers(named) in ((), _version(known), _numbers(known)))
    )
