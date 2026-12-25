"""What every data source looks like to the rest of the service.

To add one that delivers documents, see "How to add a connector" in
docs/specs/006-sources.md and DocumentSource in documents.py.
"""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import ClassVar, Self

from pydantic import SecretStr

from stockme.config import Settings
from stockme.db import SessionFactory
from stockme.models import Company, Country
from stockme.sources.client import Http, SourceError


class RoundOverError(SourceError):
    """Nobody else would get an answer now, so the daily collection stops until its next look."""


@dataclass(frozen=True)
class Allowance:
    """What a source may use of a limited number of calls today (UTC), and who waits for more."""

    calls_per_day: int
    spent: int
    calls_per_request: int
    waiting: Sequence[str]  # Companies and indices, the next one first.


class Source(ABC):
    """Collects for one company at a time and stores what it finds.

    What that is and which table it goes to is up to the source. Those with
    documents for agents build on DocumentSource, which does the storing.
    """

    name: ClassVar[str]
    needs: ClassVar[str]  # The environment variable without which it is off.
    # All that it can cover. An instance may narrow it down to what it does with its settings.
    countries: frozenset[Country]
    # Also collected once a day without being asked, for companies with an event ahead.
    daily: ClassVar[bool] = False
    # Brings news, which whoever looks back on a result waits for.
    news: ClassVar[bool] = False
    # The daily collection covers companies without an event ahead as well. For
    # sources that find such events.
    without_event: ClassVar[bool] = False

    @classmethod
    @abstractmethod
    def from_settings(cls, settings: Settings, http: Http) -> Self | None:
        """None when the setting that it needs is missing."""

    @abstractmethod
    async def collect(self, company: Company, sessions: SessionFactory) -> int:
        """Returns how many new things were stored.

        Raises SourceError when the source does not deliver. It may be cancelled at
        any time, and it is called again after an error or on request, so it stores each thing as
        soon as it is complete and never twice. No database session stays open
        while it waits for the network.
        """

    async def start_round(self, missing: Sequence[Company], sessions: SessionFactory) -> None:
        """Collects what belongs to no company, such as an index, before next_up() is asked.

        The daily collection calls this once in each round.
        """
        return None

    async def next_up(
        self, missing: Sequence[Company], sessions: SessionFactory
    ) -> Sequence[Company]:
        """Whom the daily collection takes now, of those that are missing today.

        A source with a daily allowance puts them in order and leaves out who has to wait.
        """
        return missing

    async def allowance(
        self, missing: Sequence[Company], sessions: SessionFactory
    ) -> Allowance | None:
        """None if nothing limits how often it may be asked in a day."""
        return None


def filled(value: SecretStr | str | None) -> str | None:
    """A setting that is blank counts as missing, since Docker Compose passes it like that."""
    text = value.get_secret_value() if isinstance(value, SecretStr) else value
    return (text or "").strip() or None
