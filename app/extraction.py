"""Stage 1: read a PDF page by page into headings, paragraphs and tables.

Nothing here is specific to one kind of document. Every threshold is a setting.
"""
from __future__ import annotations

import math
import bisect
import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from .ocr import OCRUnavailable, read_digits
from .settings import Settings

CLOSING_PUNCTUATION = (".", "!", "?", ":", ";", ")", '"', "\u201d")


log = logging.getLogger("rag.extraction")


class ExtractionError(Exception):
    """The file could not be opened as a PDF."""


@dataclass
class Line:
    text: str
    size: float
    bold: bool
    y0: float
    page: int
    sentence: bool = False  # part of a complete sentence set in large or bold type (D31)
    x0: float = 0.0
    x1: float = 0.0
    label: str = ""  # a number drawn as a picture beside this line (D48)


@dataclass
class Item:
    kind: str  # "heading", "paragraph" or "table"
    page: int
    text: str = ""
    page_end: int = 0
    size: float = 0.0
    level: int = 0  # headings only: 1 is the largest
    rows: list[list[str]] = field(default_factory=list)  # tables only, first row is the header
    name: str = ""  # tables only: added to the section path (D50)
    outline: bool = False  # a heading taken from the PDF's own outline (D51)

    def __post_init__(self) -> None:
        if not self.page_end:
            self.page_end = self.page


@dataclass
class PageInfo:
    number: int
    chars: int
    needs_ocr: bool
    ocr: bool = False  # set when the page text came from OCR


@dataclass
class Document:
    name: str
    title: str
    pages: list[PageInfo]
    items: list[Item]
    repaired: bool = False  # the file was damaged and rebuilt on opening, so text may be missing


@dataclass
class TableBox:
    bbox: tuple[float, float, float, float]
    rows: list[list[str]]
    name: str = ""


# ---------------------------------------------------------------- reading a page


def _is_bold(span: dict) -> bool:
    return bool(span["flags"] & 16) or "bold" in span["font"].lower()


def _inside(boxes: list[TableBox], x: float, y: float) -> bool:
    return any(b.bbox[0] <= x <= b.bbox[2] and b.bbox[1] <= y <= b.bbox[3] for b in boxes)


def _clean_cell(cell: str | None) -> str:
    return re.sub(r"\s+", " ", cell or "").strip()


def find_tables(page: pymupdf.Page) -> list[TableBox]:
    """Tables PyMuPDF can see. A table needs at least two rows and two columns."""
    try:
        found = page.find_tables().tables
    except Exception:  # a layout the finder cannot handle is treated as having no tables
        return []
    boxes = []
    for table in found:
        rows = [[_clean_cell(c) for c in row] for row in table.extract()]
        rows = [r for r in rows if any(r)]
        if len(rows) >= 2 and len(rows[0]) >= 2:
            boxes.append(TableBox(tuple(table.bbox), rows))
    return boxes


def _cells(words: list[tuple], settings: Settings) -> list[str]:
    """Split the words of one row into cells: a wide horizontal gap starts a new cell, and words above one another
    (a wrapped cell) stay together."""
    groups: list[list[tuple]] = []
    right = 0.0
    for word in sorted(words, key=lambda w: w[0]):
        if groups and word[0] - right <= settings.column_gap_ems * (word[3] - word[1]):
            groups[-1].append(word)
            right = max(right, word[2])
        else:
            groups.append([word])
            right = word[2]
    return [" ".join(w[4] for w in sorted(g, key=lambda w: (round(w[3]), w[0]))) for g in groups]


def find_ruled_tables(page: pymupdf.Page, taken: list[TableBox], settings: Settings) -> list[TableBox]:
    """Tables drawn with horizontal lines only, which the table finder does not see (D50)."""
    if not settings.ruled_table_max_words:
        return []
    wide = settings.ruled_table_min_width * page.rect.width
    drawn = sorted(
        (d["rect"] for d in page.get_drawings() if d["rect"].height < 2 and d["rect"].width >= wide), key=lambda r: r.y0
    )
    rules = [r for i, r in enumerate(drawn) if i == 0 or r.y0 - drawn[i - 1].y0 >= 2]  # one line is often drawn twice
    if len(rules) < 3:  # top, under the header, under one row
        return []
    words = page.get_text("words")
    found: list[TableBox] = []
    rows: list[list[str]] = []
    top = bottom = 0.0
    x0 = x1 = 0.0

    def close() -> None:
        cells = [c for r in rows for c in r]
        if (
            len(rows) >= 2
            and len(rows[0]) >= 2
            and all(len(r) <= len(rows[0]) for r in rows)
            and sum(len(c.split()) for c in cells) / len(cells) <= settings.ruled_table_max_words
            and not _inside(taken, (x0 + x1) / 2, (top + bottom) / 2)
        ):
            found.append(TableBox((x0, top, x1, bottom), list(rows), name="" if rows[0][0].endswith(":") else rows[0][0]))  # "Insurer:" is a label
        rows.clear()

    for above, below in zip(rules, rules[1:]):
        inside = [
            w for w in words
            if above.y0 <= (w[1] + w[3]) / 2 < below.y0 and w[0] >= above.x0 - 2 and w[2] <= above.x1 + 2
        ]
        same_width = abs(above.x0 - below.x0) < 3 and abs(above.x1 - below.x1) < 3
        if not inside or not same_width:
            close()
            continue
        if not rows:
            top, x0, x1 = above.y0, above.x0, above.x1
        rows.append(_cells(inside, settings))
        bottom = below.y0
    close()
    return found


def _split_spans(spans: list[dict], settings: Settings) -> list[list[dict]]:
    """Group the spans of one line into segments: a wide gap between spans starts a new segment (D27)."""
    groups: list[list[dict]] = [[spans[0]]]
    for prev, span in zip(spans, spans[1:]):
        if span["bbox"][0] - prev["bbox"][2] > settings.column_gap_ems * max(prev["size"], span["size"]):
            groups.append([])
        groups[-1].append(span)
    return groups


def column_order(segments: list[Line], page_width: float, settings: Settings) -> list[Line] | None:
    """Reorder text segments column by column when the page has two or more columns of running text (D27).

    Columns are found from vertical gutters that no narrow segment crosses. A band counts only if it is wide,
    has many segments, and averages several words per segment, so a label column or a borderless table is not
    read as a column. Segments that span the page split it into stretches, each read column by column.
    Returns None when the page is not multi-column."""
    wide_limit = 0.6 * page_width
    narrow = [s for s in segments if s.x1 - s.x0 <= wide_limit]
    if len(narrow) < 8:
        return None
    lo = min(s.x0 for s in narrow)
    count = [0] * (int((max(s.x1 for s in narrow) - lo) * 2) + 2)  # half-point steps
    for s in narrow:
        for x in range(int((s.x0 - lo) * 2), int((s.x1 - lo) * 2) + 1):
            count[x] += 1
    stray = int(0.02 * len(narrow))  # a few segments may overshoot their column (font metrics)
    covered = [n > stray for n in count]
    cuts, run = [], 0
    for i, c in enumerate(covered):
        run = 0 if c else run + 1
        if not c and (i + 1 == len(covered) or covered[i + 1]) and run / 2 >= settings.column_min_gutter:
            cuts.append(lo + (i - run / 2) / 2)  # the middle of the gap
    edges = [float("-inf")] + cuts + [float("inf")]
    bands = list(zip(edges, edges[1:]))
    members: list[list[Line]] = [[] for _ in bands]
    for s in narrow:
        centre = (s.x0 + s.x1) / 2
        for k, (a, b) in enumerate(bands):
            if a <= centre < b:
                members[k].append(s)
    good = [
        k for k, m in enumerate(members)
        if len(m) >= 4
        and max(s.x1 for s in m) - min(s.x0 for s in m) >= 0.15 * page_width
        and sum(len(s.text.split()) for s in m) / len(m) >= settings.column_min_words
    ]
    if len(good) < 2:
        return None
    first, last = good[0], good[-1]
    band_of = {}
    for k in range(first, last + 1):  # bands between the outer two are columns too, when they are good
        if k in good:
            for s in members[k]:
                band_of[id(s)] = k
    out: list[Line] = []
    stretch: dict[int, list[Line]] = {}

    def flush() -> None:
        for k in sorted(stretch):
            out.extend(sorted(stretch[k], key=lambda s: s.y0))
        stretch.clear()

    for s in sorted(segments, key=lambda s: (s.y0, s.x0)):
        k = band_of.get(id(s))
        if k is None:
            flush()
            out.append(s)
        else:
            stretch.setdefault(k, []).append(s)
    flush()
    return out


def read_lines(page: pymupdf.Page, tables: list[TableBox], settings: Settings) -> list[Line]:
    """Text lines outside tables. Single-column pages keep the order PyMuPDF reports; pages with columns of
    running text are read column by column (D27)."""
    lines: list[Line] = []
    segments: list[Line] = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for raw in block["lines"]:
            spans = [s for s in raw["spans"] if s["text"].strip()]
            if not spans:
                continue
            x0, y0, x1, y1 = raw["bbox"]
            if _inside(tables, (x0 + x1) / 2, (y0 + y1) / 2):
                continue
            text = re.sub(r"\s+", " ", "".join(s["text"] for s in raw["spans"])).strip()
            if not any(ch.isalnum() for ch in text):
                continue  # a rule or a row of asterisks (D28)
            lines.append(
                Line(text, max(s["size"] for s in spans), all(_is_bold(s) for s in spans), y0, page.number + 1,
                     x0=x0, x1=x1)
            )
            for group in _split_spans(spans, settings):
                seg_text = re.sub(r"\s+", " ", "".join(s["text"] for s in group)).strip()
                if any(ch.isalnum() for ch in seg_text):
                    segments.append(
                        Line(seg_text, max(s["size"] for s in group), all(_is_bold(s) for s in group), y0,
                             page.number + 1, x0=group[0]["bbox"][0], x1=group[-1]["bbox"][2])
                    )
    ordered = column_order(segments, page.rect.width, settings)
    return ordered if ordered is not None else lines


# ---------------------------------------------------- numbers drawn as pictures


def number_pictures(page: pymupdf.Page, lines: list[Line], settings: Settings, cache: dict) -> list[tuple[Line, str]]:
    """Tiny images just left of a text line, with the digits OCR reads in each ("" when it reads none)."""
    found = []
    for info in sorted(page.get_image_info(), key=lambda i: i["bbox"][1]):
        box = pymupdf.Rect(info["bbox"])
        if box.width > settings.margin_number_max_width or box.height > settings.margin_number_max_height:
            continue
        beside = [l for l in lines if l.x0 >= box.x1 and abs(l.y0 - box.y0) <= l.size]
        if not beside:
            continue
        # Keyed by what is drawn, not by the stored image: Word puts the digit's shape in a mask over one
        # shared block of colour, so different numbers can have the same image digest
        png = page.get_pixmap(dpi=600, clip=box).tobytes("png")
        if png not in cache:  # the same bullet icon repeated is read once
            cache[png] = read_digits(png)
        found.append((min(beside, key=lambda l: l.x0), cache[png]))
    return found


def label_lines(found: list[tuple[Line, str]], settings: Settings) -> None:
    """Attach the numbers to their lines, only if they behave like numbering: enough of them, increasing."""
    values = [int(text) if text else None for _, text in found]
    accepted: list[int | None] = [None] * len(values)
    last = 0
    for i, value in enumerate(values):
        later = [v for v in values[i + 1 : i + 3] if v is not None]
        # a misread is out of step with the number before it, or with both numbers after it
        if value is not None and value > last and (not later or any(v > value for v in later)):
            accepted[i] = last = value
    if sum(v is not None for v in accepted) < settings.margin_number_min_count:
        return
    for i in range(1, len(accepted) - 1):  # one unread picture between two numbers with exactly one missing
        before, after = accepted[i - 1], accepted[i + 1]
        if accepted[i] is None and before is not None and after == before + 2:
            accepted[i] = before + 1
    for (line, _), value in zip(found, accepted):
        if value is not None:
            line.label = str(value)


# ---------------------------------------------------- headers, footers, body size


def _key(text: str) -> str:
    return re.sub(r"\d+", "#", text.lower()).strip()


def _in_margin(line: Line, page_height: float, settings: Settings) -> bool:
    return line.y0 < page_height * settings.margin_ratio or line.y0 > page_height * (1 - settings.margin_ratio)


def repeated_keys(pages: list[list[Line]], heights: list[float], settings: Settings) -> set[str]:
    """Margin lines that repeat on enough pages are headers, footers or page numbers."""
    if len(pages) < 2:
        return set()
    counts: Counter[str] = Counter()
    seen: dict[str, set[int]] = {}
    for number, (lines, height) in enumerate(zip(pages, heights), start=1):
        keys = {_key(l.text) for l in lines if _in_margin(l, height, settings)}
        counts.update(keys)
        for key in keys:
            seen.setdefault(key, set()).add(number)
    needed = max(2, math.ceil(settings.repeat_line_ratio * len(pages)))
    found = {key for key, n in counts.items() if n >= needed}
    # D32: a line on nearly every odd page, or every even page, among the pages that have text
    text_pages = [n for n, lines in enumerate(pages, start=1) if sum(len(l.text) for l in lines) >= settings.ocr_min_chars]
    for parity in (0, 1):
        group = [n for n in text_pages if n % 2 == parity]
        if len(group) < 2:
            continue
        need = max(2, math.ceil(0.9 * len(group)))
        found |= {key for key, pgs in seen.items() if len(pgs & set(group)) >= need}
    return found


def drop_section_running_lines(pages: list[list[Line]], heights: list[float], settings: Settings) -> list[list[Line]]:
    """Drop headers and footers that run through one section only, so they never reach half the file (D43).

    A margin line counts when the same words (numbers ignored) sit in the margin of `section_repeat_min_pages` or
    more pages that are at most one page apart. A copy set clearly larger than usual is the section's own title on
    its first page, so it stays."""
    if not settings.section_repeat_min_pages:
        return pages
    found: dict[str, list[tuple[int, Line]]] = {}
    for number, (lines, height) in enumerate(zip(pages, heights)):
        for line in lines:
            key = _key(line.text)
            if sum(ch.isalpha() for ch in key) >= 3 and _in_margin(line, height, settings):
                found.setdefault(key, []).append((number, line))
    drop: set[int] = set()
    for hits in found.values():
        runs: list[list[tuple[int, Line]]] = []
        for number, line in hits:
            if runs and number - runs[-1][-1][0] <= 2:
                runs[-1].append((number, line))
            else:
                runs.append([(number, line)])
        for run in runs:
            if len({n for n, _ in run}) < settings.section_repeat_min_pages:
                continue
            usual = sorted(line.size for _, line in run)[len(run) // 2]
            drop.update(id(line) for _, line in run if line.size < usual * settings.heading_size_ratio)
    return [[line for line in lines if id(line) not in drop] for lines in pages]


def body_size(lines: list[Line]) -> float:
    """The most common font size, weighted by characters."""
    weights: Counter[float] = Counter()
    for line in lines:
        weights[round(line.size * 2) / 2] += len(line.text)
    return weights.most_common(1)[0][0] if weights else 0.0


def page_body_size(lines: list[Line], file_body: float, settings: Settings) -> float:
    """Body size of one page (D30). A page with little text uses the size for the whole file."""
    if sum(len(l.text) for l in lines) < settings.body_size_min_chars:
        return file_body
    return body_size(lines)


# ------------------------------------------------------------------- headings


def mark_sentences(lines: list[Line], settings: Settings) -> None:
    """Flag lines that belong to a complete sentence set in large or bold type: emphasis, not a heading (D31).

    A run is consecutive lines of one size and weight with no paragraph gap, so a sentence that wraps counts once."""
    run: list[Line] = []

    def close() -> None:
        text = " ".join(l.text for l in run)
        if run and text.endswith(".") and len(text.split()) >= settings.heading_sentence_min_words:
            for l in run:
                l.sentence = True
        run.clear()

    for line in lines:
        if run and (
            line.page != run[-1].page
            or abs(line.size - run[-1].size) > 0.1
            or line.bold != run[-1].bold
            or starts_new_paragraph(run[-1], line, settings)
        ):
            close()
        run.append(line)
    close()


def _is_sentence(line: Line, settings: Settings) -> bool:
    return line.sentence


def _is_size_heading(line: Line, body: float, settings: Settings) -> bool:
    return (
        line.size >= body * settings.heading_size_ratio
        and len(line.text) <= settings.heading_max_chars
        and not _is_sentence(line, settings)
    )


def _is_bold_heading(line: Line, body: float, settings: Settings) -> bool:
    return (
        line.bold
        and line.size >= body * 0.99
        and len(line.text) <= settings.bold_heading_max_chars
        and not _is_sentence(line, settings)
    )


def heading_sizes(lines: list[Line], body: float, settings: Settings) -> list[float]:
    """Distinct heading sizes, largest first. The index in this list gives the level."""
    sizes = {round(l.size * 2) / 2 for l in lines if _is_size_heading(l, body, settings)}
    return sorted(sizes, reverse=True)


def heading_level(line: Line, body: float, sizes: list[float], settings: Settings) -> int:
    """0 for body text, else 1 (largest) and up. Bold body-size lines rank below every size."""
    if _is_size_heading(line, body, settings):
        return sizes.index(round(line.size * 2) / 2) + 1
    if _is_bold_heading(line, body, settings):
        return len(sizes) + 1
    return 0


# ----------------------------------------------------------------- paragraphs


def join_lines(a: str, b: str) -> str:
    """Join two lines of one paragraph. Remove a line-end hyphen unless a digit is involved."""
    if a.endswith("-") and len(a) > 1 and a[-2].isalpha() and b[:1].islower():
        words = a.split()[-1] + " " + b.split()[0]
        if not any(c.isdigit() for c in words):
            return a[:-1] + b
    return a + " " + b


def starts_new_paragraph(prev: Line, line: Line, settings: Settings) -> bool:
    gap = line.y0 - prev.y0
    return gap <= 0 or gap > settings.paragraph_gap_ratio * prev.size


class _PageBuilder:
    """Turns one page's lines and tables into items, tables in position among the text."""

    def __init__(self, body: float, sizes: list[float], settings: Settings, tables: list[TableBox], page: int,
                 entries: list[tuple[float, int, str]] = (), depth: int = 0):
        self.body, self.sizes, self.settings, self.page = body, sizes, settings, page
        self.entries = sorted(entries, key=lambda e: e[0])  # (y, level, title) from the outline
        self.outline_titles = {_key_text(title) for _, _, title in entries}
        self.base = depth  # headings found by type rank below the outline's
        self.pending = sorted(tables, key=lambda t: t.bbox[1])
        self.items: list[Item] = []
        self.current: Item | None = None
        self.prev: Line | None = None

    def _close(self) -> None:
        if self.current:
            self.items.append(self.current)
        self.current = None

    def _emit_tables_before(self, y: float | None) -> None:
        while self.pending and (y is None or self.pending[0].bbox[1] <= y):
            table = self.pending.pop(0)
            self._close()
            text = "\n".join(" | ".join(r) for r in table.rows)
            self.items.append(Item("table", self.page, text=text, rows=table.rows, name=table.name))
            self.prev = None

    def _add_heading(self, line: Line, level: int) -> None:
        wraps = (
            self.current is not None
            and self.current.kind == "heading"
            and self.current.level == level
            and self.prev is not None
            and not starts_new_paragraph(self.prev, line, self.settings)
        )
        if wraps:
            self.current.text = join_lines(self.current.text, line.text)
        else:
            self._close()
            self.current = Item("heading", self.page, text=line.text, size=line.size, level=level)

    def _add_text(self, line: Line) -> None:
        continues = (
            self.current is not None
            and self.current.kind == "paragraph"
            and self.prev is not None
            and not starts_new_paragraph(self.prev, line, self.settings)
        )
        if continues:
            self.current.text = join_lines(self.current.text, line.text)
        else:
            self._close()
            self.current = Item("paragraph", self.page, text=line.text, size=line.size)

    def _add_label(self, line: Line) -> None:
        """A number belongs to the heading just above it; without one it starts a section of its own (D48)."""
        if self.current is not None and self.current.kind == "heading":
            self.current.text = f"{line.label} {self.current.text}"
        else:
            self._close()
            self.current = Item("heading", self.page, text=line.label, size=line.size, level=self.base + len(self.sizes) + 1)
        self.prev = None  # the text that follows never wraps into the heading

    def add_line(self, line: Line) -> None:
        self._emit_outline_before(line.y0)
        self._emit_tables_before(line.y0)
        if line.label:
            self._add_label(line)
        level = heading_level(line, self.body, self.sizes, self.settings)
        if level:
            level = self.base + level
            if _key_text(line.text) in self.outline_titles:
                self.prev = line
                return  # the outline already gave this heading
        if level:
            self._add_heading(line, level)
        else:
            self._add_text(line)
        self.prev = line

    def _emit_outline_before(self, y: float | None) -> None:
        while self.entries and (y is None or self.entries[0][0] <= y):
            _, level, title = self.entries.pop(0)
            self._close()
            self.items.append(Item("heading", self.page, text=title, level=level, outline=True))
            self.prev = None

    def finish(self) -> list[Item]:
        self._emit_outline_before(None)
        self._close()
        self._emit_tables_before(None)
        return self.items


def _key_text(text: str) -> str:
    """Text compared without case, spaces or punctuation."""
    return re.sub(r"[\W_]+", "", text.lower())


def in_page_order(entries: list[tuple]) -> list[tuple]:
    """The longest run of (level, page, title) entries whose pages never go backwards. A few bookmarks that point
    elsewhere (a cross-reference, a wrong target) are dropped instead of losing the whole outline."""
    ends, chains = [], []  # ends[n] is the lowest last page of a run of n+1 entries, chains[n] that run
    for entry in entries:
        n = bisect.bisect_right(ends, entry[1])
        chain = (entry, chains[n - 1] if n else None)
        ends[n:n + 1], chains[n:n + 1] = [entry[1]], [chain]
    out, chain = [], chains[-1] if chains else None
    while chain:
        out.append(chain[0])
        chain = chain[1]
    return out[::-1]


def confirmed_share(entries: list[tuple], texts: list[str], min_chars: int) -> float:
    """The share of outline entries whose title words are on the page they point to. Pages with no text (scans) cannot
    be judged and are left out; 1.0 when none can be judged."""
    judged = found = 0
    for _, page, title in entries:
        text = _key_text(texts[page - 1])
        words = [w for w in re.findall(r"[^\W_]+", title.lower()) if len(w) >= 3]
        if len(text) >= min_chars and words:
            judged += 1
            found += 2 * sum(w in text for w in words) >= len(words)
    return found / judged if judged else 1.0


def outline_entries(toc: list, pages: int, settings: Settings) -> list[tuple[int, int, str]]:
    """(level, page, title) from the PDF's outline in page order, or nothing if it is too short (D51)."""
    entries = [(level, page, " ".join(title.split())) for level, title, page in toc if 1 <= page <= pages and title.strip()]
    entries = in_page_order(entries)
    if not settings.outline_min_entries or len(entries) < settings.outline_min_entries:
        return []
    top = min(level for level, _, _ in entries)
    return [(level - top + 1, page, title) for level, page, title in entries]


def place_entry(title: str, lines: list[Line], height: float) -> float:
    """Where an outline entry goes on its page: at the line that carries its title, else at the top. A title near
    the top also goes to the top, so the lines just above it (a section number) stay with it."""
    want = _key_text(title)
    for line in lines:
        have = _key_text(line.text)
        if have == want or (len(have) >= 8 and have in want):
            return line.y0 if line.y0 > height / 4 else float("-inf")
    return float("-inf")


def merge_page_breaks(items: list[Item]) -> list[Item]:
    """Join a paragraph that runs across a page break: no closing punctuation, then a lowercase start."""
    merged: list[Item] = []
    for item in items:
        prev = merged[-1] if merged else None
        continues = (
            prev is not None
            and prev.kind == "paragraph"
            and item.kind == "paragraph"
            and item.page == prev.page_end + 1
            and not prev.text.endswith(CLOSING_PUNCTUATION)
            and item.text[:1].islower()
        )
        if continues:
            prev.text = join_lines(prev.text, item.text)
            prev.page_end = item.page_end
        else:
            merged.append(item)
    return merged


def demote_heading_lists(items: list[Item], large_levels: int, settings: Settings) -> list[Item]:
    """Headings in large type, of one level with nothing between them, are a list and not a hierarchy (D49). Left as
    headings, their text reaches no chunk and the last one becomes the parent of everything after it. Bold headings
    at body size (levels past `large_levels`) are left alone: titles and numbered clauses often come in a row."""
    out: list[Item] = []
    run: list[Item] = []

    def close() -> None:
        if len(run) >= settings.heading_list_min:
            out.extend(Item("paragraph", i.page, text=i.text, size=i.size) for i in run)
        else:
            out.extend(run)
        run.clear()

    for item in items:
        listable = item.kind == "heading" and not item.outline and item.level <= large_levels
        if listable and (not run or item.level == run[-1].level):
            run.append(item)
            continue
        close()
        (run if listable else out).append(item)
    close()
    return out


# ------------------------------------------------------------------ the document


def document_title(items: list[Item], name: str, top: int = 1) -> str:
    """The first top-level heading in the first two pages, else the file name."""
    for item in items:
        if item.kind == "heading" and not item.outline and item.level == top and item.page <= 2:
            return item.text
    return re.sub(r"[_\s]+", " ", Path(name).stem).strip()


def _page_chars(lines: list[Line], tables: list[TableBox]) -> int:
    return sum(len(l.text) for l in lines) + sum(len(c) for t in tables for r in t.rows for c in r)


def extract_pdf(source: bytes | str | Path, name: str, settings: Settings) -> Document:
    try:
        pdf = pymupdf.open(stream=source, filetype="pdf") if isinstance(source, bytes) else pymupdf.open(source)
    except Exception as exc:
        raise ExtractionError(f"Cannot open {name} as a PDF: {exc}") from exc
    with pdf:
        if not pdf.is_pdf:  # MuPDF also opens images and other formats, whatever the file is called
            raise ExtractionError(f"{name} is not a PDF")
        if pdf.needs_pass:
            raise ExtractionError(f"{name} is password-protected: remove the password and add it again")
        tables = []
        for p in pdf:
            boxed = find_tables(p)
            tables.append(boxed + find_ruled_tables(p, boxed, settings))
        raw = [read_lines(p, t, settings) for p, t in zip(pdf, tables)]
        heights = [p.rect.height for p in pdf]
        try:
            cache: dict = {}
            label_lines([f for p, lines in zip(pdf, raw) for f in number_pictures(p, lines, settings, cache)], settings)
        except OCRUnavailable:
            pass  # no Tesseract: the numbers stay missing, as before
        repaired = pdf.is_repaired
        entries = outline_entries(pdf.get_toc(), len(heights), settings)
        if entries and settings.outline_min_match:
            share = confirmed_share(entries, [p.get_text() for p in pdf], settings.ocr_min_chars)
            if share < settings.outline_min_match:
                log.warning(json.dumps({"event": "outline_ignored", "file": name, "confirmed": round(share, 2)}))
                entries = []
    drop = repeated_keys(raw, heights, settings)
    pages = [
        [l for l in lines if not (_in_margin(l, h, settings) and _key(l.text) in drop)]
        for lines, h in zip(raw, heights)
    ]
    pages = drop_section_running_lines(pages, heights, settings)
    for lines in pages:
        mark_sentences(lines, settings)
    all_lines = [l for lines in pages for l in lines]
    file_body = body_size(all_lines)
    bodies = [page_body_size(lines, file_body, settings) for lines in pages]
    sizes = sorted(
        {s for lines, b in zip(pages, bodies) for s in heading_sizes(lines, b, settings)}, reverse=True
    )

    depth = max((level for level, _, _ in entries), default=0)
    items: list[Item] = []
    infos: list[PageInfo] = []
    for number, (lines, boxes, body) in enumerate(zip(pages, tables, bodies), start=1):
        here = [(place_entry(t, lines, heights[number - 1]), level, t) for level, page, t in entries if page == number]
        builder = _PageBuilder(body, sizes, settings, boxes, number, here, depth)
        for line in lines:
            builder.add_line(line)
        items.extend(builder.finish())
        chars = _page_chars(lines, boxes)
        infos.append(PageInfo(number, chars, needs_ocr=chars < settings.ocr_min_chars))
    items = merge_page_breaks(demote_heading_lists(items, depth + len(sizes), settings))
    return Document(name, document_title(items, name, depth + 1), infos, items, repaired=repaired)
