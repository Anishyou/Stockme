import asyncio
import re
from bisect import bisect_right
from collections import defaultdict
from functools import cached_property
from html.parser import HTMLParser

# Never shown to a reader. Tags with "ix:" are from the machine-readable part of
# filings; most of them wrap visible figures, but these are a hidden data dump.
HIDDEN = {"script", "style", "template", "title", "ix:header", "ix:hidden"}
HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
BLOCKS = {
    *("address", "article", "aside", "blockquote", "body", "br", "caption", "dd", "div", "dl"),
    *("dt", "figcaption", "figure", "footer", "form", "header", "hr", "li", "main", "nav", "ol"),
    *("p", "pre", "section", "table", "tr", "ul", *HEADINGS),
}
NEVER_END = {
    *("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param"),
    *("source", "track", "wbr"),
}
CELLS = ("td", "th")
GROUPS = ("thead", "tbody", "tfoot")
RAISED = {"sup", "sub"}
# Tags whose end may be missing: which open ones a new one ends, and within what.
IMPLIED = {
    **dict.fromkeys(CELLS, (CELLS, ("tr", "table"))),
    "tr": (("tr", *CELLS), ("table",)),
    **dict.fromkeys(GROUPS, ((*GROUPS, "tr", *CELLS), ("table",))),
    "li": (("li",), ("ul", "ol", *CELLS)),
    **dict.fromkeys(("dt", "dd"), (("dt", "dd"), ("dl", *CELLS))),
    **dict.fromkeys(HEADINGS, (HEADINGS, CELLS)),
}
MOST_COLUMNS = 100  # That one cell may span. Browsers stop at 1000.

# Characters that no page contains stand around raised text until its line is complete.
RAISED_TEXT = re.compile(r" ?\x01 ?([^\x01\x02]*)\x02?")
JOINED = {"st", "nd", "rd", "th", "tm", "sm", "®", "™"}


class _Table:
    """Which columns hold anything at all. Text outside of tables is in a table of its own."""

    def __init__(self) -> None:
        self.used: set[int] = set()

    @cached_property
    def columns(self) -> list[int]:
        return sorted(self.used)

    def line(self, row: dict[int, str]) -> str:
        """An empty cell keeps its place, unless its whole column is empty."""
        columns = self.columns[: bisect_right(self.columns, max(row))]
        return " | ".join(row.get(column, "") for column in columns).replace("|  ", "| ").strip()


class _Reader(HTMLParser):
    """Keeps track of the open tags, as a browser does, to know what is hidden until when."""

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[tuple[_Table, dict[int, str]]] = []
        self._tables = [_Table()]
        self._row: dict[int, str] = {}
        self._column = self._next_column = 0
        self._text: list[str] = []  # Of the current cell or paragraph.
        self._open: list[tuple[str, bool]] = []  # Tag, and whether it hides its content.
        self._places: defaultdict[str, list[int]] = defaultdict(list)  # In the list above.
        self._hiding = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if (tag in BLOCKS and tag != "br") or tag in CELLS:
            self._end_from(self._places["p"][-1:])
        if tag in IMPLIED:
            ended, within = IMPLIED[tag]
            limit = self._last(within)
            self._end_from([p for t in ended for p in self._places[t][-1:] if p > limit])
        self._break(tag)
        if tag in NEVER_END:
            return
        given = dict(attrs)
        if tag in CELLS and not self._hiding:
            self._end_cell()
            # Text can stand before the first cell, such as after a table inside a cell.
            self._column = self._next_column + (self._next_column in self._row)
            self._next_column = self._column + _width(given)
        hides = tag in HIDDEN or _hides(given)
        self._places[tag].append(len(self._open))
        self._open.append((tag, hides))
        self._hiding += hides
        if tag == "table":
            self._tables.append(_Table())
        if tag in RAISED:
            self._write("\x01")

    def handle_endtag(self, tag: str) -> None:
        # An end inside a cell does not reach tags outside of it.
        within = IMPLIED[tag][1] if tag in IMPLIED else () if tag == "table" else CELLS
        limit = self._last(within)
        self._end_from([p for p in self._places[tag][-1:] if p > limit])
        self._break(tag)

    def handle_data(self, data: str) -> None:
        if self._places["pre"] and not self._in_cell():
            for number, line in enumerate(data.split("\n")):
                if number:
                    self._break("br")
                self._write(line)
        else:
            self._write(data)

    def finish(self) -> None:
        self.close()
        self._end_from([0] if self._open else [])
        self._end_line()

    def _end_from(self, places: list[int]) -> None:
        """Ends the first of these tags and everything that is still open inside it."""
        while places and len(self._open) > min(places):
            tag, hides = self._open.pop()
            self._places[tag].pop()
            if tag in RAISED:
                self._write("\x02")
            if tag == "table":
                if not self._hiding:
                    self._end_line()
                self._tables.pop()
            self._hiding -= hides

    def _last(self, tags: tuple[str, ...]) -> int:
        return max((p for tag in tags for p in self._places[tag][-1:]), default=-1)

    def _in_cell(self) -> bool:
        return self._last(CELLS) > self._last(("table",))

    def _write(self, text: str) -> None:
        if not self._hiding:
            self._text.append(text)

    def _break(self, tag: str) -> None:
        if self._hiding or tag not in BLOCKS:
            return
        # A paragraph inside a cell must not tear its row apart.
        if self._in_cell() and tag not in ("table", "tr"):
            self._text.append(" ")
        else:
            self._end_line()

    def _end_cell(self) -> None:
        text = " ".join("".join(self._text).split())
        self._text = []
        if "\x01" in text:
            text = " ".join(RAISED_TEXT.sub(_lower, text).replace("\x02", "").split())
        if text:
            before = self._row.get(self._column)
            self._row[self._column] = f"{before} {text}" if before else text
            self._tables[-1].used.add(self._column)

    def _end_line(self) -> None:
        self._end_cell()
        if self._row:
            self.lines.append((self._tables[-1], self._row))
        self._row = {}
        self._column = self._next_column = 0


def _lower(raised: re.Match[str]) -> str:
    """Keeps a footnote mark from becoming a digit of the figure before it."""
    text = raised[1].strip()
    if text.lower() in JOINED:
        return text
    return f" {text}" if text.startswith(("(", "[")) or not text else f" [{text}]"


def _width(attributes: dict[str, str | None]) -> int:
    span = (attributes.get("colspan") or "").strip()
    return min(int(span), MOST_COLUMNS) if re.fullmatch("[1-9][0-9]{0,2}", span) else 1


def _hides(attributes: dict[str, str | None]) -> bool:
    if "hidden" in attributes:
        return True
    style: dict[str, str] = {}
    for declaration in (attributes.get("style") or "").lower().split(";"):
        name, _, value = declaration.partition(":")
        style[name.strip()] = value.replace("!important", "").strip()
    return style.get("display") == "none" or style.get("visibility") in ("hidden", "collapse")


def html_to_text(html: str) -> str:
    """The visible text: one line for each paragraph and table row, with | between cells."""
    reader = _Reader()
    reader.feed(html)
    reader.finish()
    return "\n".join(table.line(row) for table, row in reader.lines)


async def plain_text(html: str) -> str:
    """Off the main thread, because a long filing takes seconds."""
    return await asyncio.to_thread(html_to_text, html)
