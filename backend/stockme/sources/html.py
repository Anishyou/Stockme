import asyncio
import re
from bisect import bisect_right
from collections import defaultdict, deque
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
LAID_OUT = {*BLOCKS, *CELLS, *GROUPS}  # Moving these is layout, not a footnote mark.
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
MOST_SPANNED = 100  # Columns or rows that one cell may take.
MOST_TEXT = 10_000_000  # Several times the longest filing.
TOO_LONG = "[The rest of this page is left out: it is too long]"

# Characters that no page contains stand around raised text until its line is complete.
RAISED_TEXT = re.compile(r" ?\x01 ?([^\x01\x02]*)\x02?")
JOINED = {"st", "nd", "rd", "th", "tm", "sm", "®", "™"}


class _Table:
    """Puts cells into columns. Text outside of tables is in a table of its own."""

    def __init__(self) -> None:
        self.used: set[int] = set()  # Columns that hold anything at all.
        self.column = 0  # Of the current cell.
        self.next_column = 0
        # Places that cells from rows above take: first column, the one after the
        # last, and for how many more rows. Those that this row has passed or added
        # go to the second list. Both are in the order of columns.
        self._taken: deque[tuple[int, int, int]] = deque()
        self._passed: list[tuple[int, int, int]] = []

    def start_row(self) -> None:
        places = [*self._passed, *self._taken]
        self._taken = deque((first, end, rows - 1) for first, end, rows in places if rows)
        self._passed = []
        self.column = self.next_column = 0

    def end_group(self) -> None:
        """No cell reaches from one group of rows into the next."""
        self._taken.clear()
        self._passed.clear()

    def place_cell(self, columns: int, rows: int) -> None:
        while self._taken and self._taken[0][0] <= self.next_column:
            place = self._taken.popleft()
            self._passed.append(place)
            self.next_column = max(self.next_column, place[1])
        self.column = self.next_column
        self.next_column += columns
        if rows > 1:
            self._passed.append((self.column, self.next_column, rows - 1))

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
        self._text: list[str] = []  # Of the current cell or paragraph.
        # Tag, and whether it hides or raises its content.
        self._open: list[tuple[str, bool, bool]] = []
        self._places: defaultdict[str, list[int]] = defaultdict(list)  # In the list above.
        self._hiding = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if (tag in BLOCKS and tag != "br") or tag in CELLS:
            self._end_from(self._places["p"][-1:])
        if tag in CELLS and self._last(("tr",)) < self._last(("table",)):
            self.handle_starttag("tr", [])  # Left out in the page. A browser adds it too.
        if tag in IMPLIED:
            ended, within = IMPLIED[tag]
            limit = self._last(within)
            self._end_from([p for t in ended for p in self._places[t][-1:] if p > limit])
        self._break(tag)
        if tag in NEVER_END:
            return
        given = dict(attrs)
        style = _read_style(given)
        # Invisible text keeps its place in a table, but what is not displayed has none.
        displayed = tag not in HIDDEN and style.get("display") != "none"
        if displayed and not self._hiding:
            self._lay_out(tag, given)
        hides = not displayed or style.get("visibility") in ("hidden", "collapse")
        raises = tag in RAISED or (tag not in LAID_OUT and _raises(style))
        self._places[tag].append(len(self._open))
        self._open.append((tag, hides, raises))
        self._hiding += hides
        if tag == "table":
            self._tables.append(_Table())
        if raises:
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
            tag, hides, raises = self._open.pop()
            self._places[tag].pop()
            if raises:
                self._write("\x02")
            if tag in GROUPS:
                self._tables[-1].end_group()
            if tag == "table":
                if not self._hiding:
                    self._end_line()
                self._tables.pop()
            self._hiding -= hides

    def _lay_out(self, tag: str, attributes: dict[str, str | None]) -> None:
        table = self._tables[-1]
        if tag in GROUPS:
            table.end_group()
        elif tag == "tr":
            table.start_row()
        elif tag in CELLS:
            if table.next_column:
                self._end_cell()
            else:
                self._end_line()  # Stray text before the first cell.
            rows = _span(attributes.get("rowspan"))
            # 0 means all that follow in this group.
            table.place_cell(_span(attributes.get("colspan")) or 1, rows or MOST_SPANNED)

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
            if tag == "tr":
                self._tables[-1].column = 0  # For stray text between rows.

    def _end_cell(self) -> None:
        text = " ".join("".join(self._text).split())
        self._text = []
        if "\x01" in text:
            text = " ".join(RAISED_TEXT.sub(_lower, text).replace("\x02", "").split())
        if text:
            table = self._tables[-1]
            before = self._row.get(table.column)
            self._row[table.column] = f"{before} {text}" if before else text
            table.used.add(table.column)

    def _end_line(self) -> None:
        self._end_cell()
        if self._row:
            self.lines.append((self._tables[-1], self._row))
        self._row = {}


def _lower(raised: re.Match[str]) -> str:
    """Keeps a footnote mark from becoming a digit of the figure before it."""
    text = raised[1].strip()
    if text.lower() in JOINED:
        return text
    return f" {text}" if text.startswith(("(", "[")) or not text else f" [{text}]"


def _span(value: str | None) -> int:
    digits = re.match("[0-9]{1,4}", (value or "").strip())
    return min(int(digits[0]), MOST_SPANNED) if digits else 1


def _read_style(attributes: dict[str, str | None]) -> dict[str, str]:
    style = {"display": "none"} if "hidden" in attributes else {}
    for declaration in (attributes.get("style") or "").lower().split(";"):
        name, _, value = declaration.partition(":")
        style[name.strip()] = value.replace("!important", "").strip()
    return style


def _raises(style: dict[str, str]) -> bool:
    """Most programs that write filings raise a footnote mark by a style, not by <sup>."""
    height = style.get("vertical-align", "")
    if height in ("super", "sub", "text-top") or _is_length(height):
        return True
    moved = _is_length(style.get("top", "")) or _is_length(style.get("bottom", ""))
    return moved and style.get("position") == "relative"


def _is_length(value: str) -> bool:
    """Such as -3.5pt or 30%, but not 0."""
    number = re.match(r"[-+]?([0-9]*\.?[0-9]+)", value)
    return number is not None and float(number[1]) != 0


def html_to_text(html: str) -> str:
    """The visible text: one line for each paragraph and table row, with | between cells."""
    reader = _Reader()
    reader.feed(html)
    reader.finish()
    lines = []
    size = 0
    for table, row in reader.lines:
        lines.append(table.line(row))
        size += len(lines[-1])
        if size > MOST_TEXT:  # Wide cells can make far more text than there was HTML.
            lines[-1] = TOO_LONG
            break
    return "\n".join(lines)


async def plain_text(html: str) -> str:
    """Off the main thread, because a long filing takes seconds."""
    return await asyncio.to_thread(html_to_text, html)
