"""What every data source looks like to the rest of the service.

To add one that delivers documents, see "How to add a connector" in
docs/specs/006-sources.md and DocumentSource in documents.py.
"""

from abc import ABC, abstractmethod
from typing import ClassVar, Self

from pydantic import SecretStr

from stockme.config import Settings
from stockme.db import SessionFactory
from stockme.models import Company, Country
from stockme.sources.client import Http


class Source(ABC):
    """Collects for one company at a time and stores what it finds.

    What that is and which table it goes to is up to the source. Those with
    documents for agents build on DocumentSource, which does the storing.
    """

    name: ClassVar[str]
    needs: ClassVar[str]  # The environment variable without which it is off.
    countries: ClassVar[frozenset[Country]]
    # Also collected once a day without being asked, for companies with an event ahead.
    daily: ClassVar[bool] = False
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


def filled(value: SecretStr | str | None) -> str | None:
    """A setting that is blank counts as missing, since Docker Compose passes it like that."""
    text = value.get_secret_value() if isinstance(value, SecretStr) else value
    return (text or "").strip() or None
