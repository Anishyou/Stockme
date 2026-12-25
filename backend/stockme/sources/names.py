"""How the name of a company looks in titles."""

import re
import unicodedata

# What titles leave out of a company's name.
LEGAL_FORM = r"(?:,?\s+(?:group|ag|se|kgaa|inc|corp|co|ltd|plc)\.?)"
_AT_THE_END = re.compile(f"{LEGAL_FORM}+$", re.IGNORECASE)

# Signs that every publisher writes in its own way.
_DASHES = re.compile(r"[\s\-\u2010-\u2015\u2212]+")
_APOSTROPHES = re.compile(r"[\u2018\u2019\u02bc]")


def one_spelling(text: str) -> str:
    """Mercedes-Benz is also written with a space, and an accent can be a sign of its own."""
    text = unicodedata.normalize("NFC", text)
    return _DASHES.sub(" ", _APOSTROPHES.sub("'", text))


def name_pattern(company: str) -> str:
    """For titles in one spelling. Capitals count, or every traveller would be Travelers. But
    adidas can begin a title."""
    name = one_spelling(_AT_THE_END.sub("", company.strip()))
    either = "|".join(re.escape(n) for n in (name, name[:1].upper() + name[1:]))
    return rf"(?<!\w)(?:{either})(?!\w)"


def names_company(title: str, company: str) -> bool:
    return re.search(name_pattern(company), one_spelling(title)) is not None
