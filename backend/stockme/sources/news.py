"""What the connectors for news have in common: which items add nothing or must not get in."""

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from stockme.sources.documents import SAME_STORY, Document

# Their odds are a market price for the very question that the judges answer, and judges
# must never see one.
PREDICTION_MARKET = re.compile(
    r"polymarket|kalshi|predictit|(prediction|betting)([\s_\-\u2010\u2011]|%20)*market"
    # German: Prognosemarkt, Vorhersagemärkte, Wett-Markt. Written apart they are two words
    # that only happen to meet. The umlaut can be one sign, two signs, "ae" or part of a link.
    r"|(prognosen?|vorhersagen?|wett(en)?)[_\-\u2010\u2011]?m(a|ä|a\u0308|ae|%c3%a4)rkt",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class NewsItem:
    document: Document
    publisher: str


def without_copies(found: list[NewsItem], known: frozenset[str]) -> list[Document]:
    """One item for each id, and one for each story that a publisher sent twice."""
    # If an id comes twice, the same one has to win every time. Otherwise each collection
    # would store the other text as an edit.
    by_id: dict[str, NewsItem] = {}
    for item in sorted(found, key=lambda i: _rank(i.document)):
        by_id[item.document.source_id] = item

    # What is stored already always stays, so that none of its edits is lost. Of the rest,
    # the oldest copy does.
    order = sorted(
        by_id.values(), key=lambda i: (i.document.source_id not in known, i.document.published_at)
    )
    told: defaultdict[tuple[str, str], list[datetime]] = defaultdict(list)
    documents = []
    for item in order:
        document = item.document
        # The text names the publisher. Without one, nobody knows whether it is the same.
        times = told[document.title, document.text] if item.publisher else []
        if document.source_id not in known and any(
            abs(document.published_at - time) < SAME_STORY for time in times
        ):
            continue
        times.append(document.published_at)
        documents.append(document)
    return sorted(documents, key=lambda document: document.published_at)


def _rank(document: Document) -> tuple[datetime, str, str, str]:
    return document.published_at, document.text, document.title, document.url


def names_prediction_market(document: Document) -> bool:
    """Looks at everything that would reach a prompt."""
    shown = (document.title, document.url, document.text)
    return any(PREDICTION_MARKET.search(part) for part in shown)
