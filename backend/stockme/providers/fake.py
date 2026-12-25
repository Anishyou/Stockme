import hashlib
import json
import re
from decimal import Decimal
from typing import Any, Self

from stockme.config import Settings
from stockme.providers.base import Offer, Prices, Prompt, Provider, Reply

MADE_UP = "Written by the fake provider."
# How changes.py names the two reports, and how prompts.py shows a document.
WHICH = re.compile(r"^The earlier report: (.+)\. The newest report: (.+)\.$", re.MULTILINE)
DOCUMENT = re.compile(r"^Document (D\d+)\n.*?\n\n(.*?)\nDATA ", re.MULTILINE | re.DOTALL)
SENTENCE = re.compile(r"(?:^|(?<=[.!?] ))[A-Z][^.!?\n]{30,300}[.!?](?=\s|$)", re.MULTILINE)
OUTLOOK = re.compile(r"outlook|expect|guidance|forecast", re.IGNORECASE)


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
        if prompt.schema_name == "changes":
            return Reply(json.dumps({"changes": _changes(prompt)}), Decimal(0))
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
    return MADE_UP


def _changes(prompt: Prompt) -> list[dict[str, str]]:
    """Real sentences of the two reports, so that there is something to see. What they mean is
    made up, and the text says so."""
    documents = dict(DOCUMENT.findall(prompt.user))
    old, new = (
        [s for name in names.split(", ") for s in SENTENCE.findall(documents.get(name, ""))]
        for names in WHICH.findall(prompt.system)[0]
    )
    gone = [sentence for sentence in old if sentence not in new]
    added = [sentence for sentence in new if sentence not in old]
    about = [next((s for s in some if OUTLOOK.search(s)), None) for some in (gone, added)]
    found = []
    if about[0] and about[1]:
        found.append(("outlook", about[0], about[1]))
    found += [("promise", s, "") for s in gone if s not in about][:1]
    found += [("risk", "", s) for s in added if s not in about][:1]
    return [
        {"kind": kind, "direction": "unclear", "text": MADE_UP, "old": before, "new": after}
        for kind, before, after in found
    ]
