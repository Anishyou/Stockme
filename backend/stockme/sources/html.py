import asyncio
from html.parser import HTMLParser

# Never shown to a reader. Tags with "ix:" are from the machine-readable part of
# filings; most of them wrap visible figures, but the header is a hidden data dump.
HIDDEN = {"script", "style", "template", "title", "ix:header"}
# Others count only when they hide themselves. Tags that may lack an end, such as
# <p>, are left alone: hiding one without an end would swallow all that follows.
MAY_HIDE = {"div", "span", "table", "section"}
BLOCKS = {
    *("address", "article", "aside", "blockquote", "body", "br", "caption", "dd", "div", "dl"),
    *("dt", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6"),
    *("header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "tr", "ul"),
}
CELLS = {"td", "th"}


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._hidden_by = ""  # The tag whose end shows the text again.
        self._depth = 0
        self._in_cell = False
        self._in_pre = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._hidden_by:
            self._depth += tag == self._hidden_by
        elif tag in HIDDEN or (tag in MAY_HIDE and _hides(dict(attrs))):
            self._hidden_by, self._depth = tag, 1
            self._break(tag)
        else:
            self._in_pre |= tag == "pre"
            self._break(tag)
            if tag in CELLS:
                self._in_cell = True
                self.parts.append("\t")  # At both ends, since the closing tag is optional.

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self._hidden_by:
            self._break(tag)

    def handle_endtag(self, tag: str) -> None:
        if self._hidden_by:
            self._depth -= tag == self._hidden_by
            if self._depth == 0:
                self._hidden_by = ""
            return
        if tag == "pre":
            self._in_pre = False
        if tag in CELLS:
            self._in_cell = False
            self.parts.append("\t")
        else:
            self._break(tag)

    def handle_data(self, data: str) -> None:
        if not self._hidden_by:
            self.parts.append(data if self._in_pre else " ".join(f"|{data}|".split())[1:-1])

    def _break(self, tag: str) -> None:
        if tag in ("tr", "table"):
            self._in_cell = False
        if tag in BLOCKS:
            # A paragraph inside a cell must not tear its row apart.
            self.parts.append(" " if self._in_cell else "\n")


def _hides(attributes: dict[str, str | None]) -> bool:
    style = "".join((attributes.get("style") or "").lower().split())
    return "hidden" in attributes or "display:none" in style or "visibility:hidden" in style


def html_to_text(html: str) -> str:
    """The visible text: one line for each paragraph and table row, with | between cells."""
    reader = _Reader()
    reader.feed(html)
    reader.close()
    lines = []
    for line in "".join(reader.parts).split("\n"):
        cells = (" ".join(cell.split()) for cell in line.split("\t"))
        if text := " | ".join(cell for cell in cells if cell):
            lines.append(text)
    return "\n".join(lines)


async def plain_text(html: str) -> str:
    """Off the main thread, because a long filing takes seconds."""
    return await asyncio.to_thread(html_to_text, html)
