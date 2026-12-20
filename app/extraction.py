"""Stage 1: read a PDF page by page into headings, paragraphs and tables.

Nothing here is specific to one kind of document. Every threshold is a setting.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from .settings import Settings

CLOSING_PUNCTUATION = (".", "!", "?", ":", ";", ")", '"', "\u201d")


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


@dataclass
class Item:
    kind: str  # "heading", "paragraph" or "table"
    page: int
    text: str = ""
    page_end: int = 0
    size: float = 0.0
    level: int = 0  # headings only: 1 is the largest
    rows: list[list[str]] = field(default_factory=list)  # tables only, first row is the header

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


@dataclass
class TableBox:
    bbox: tuple[float, float, float, float]
    rows: list[list[str]]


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


def read_lines(page: pymupdf.Page, tables: list[TableBox]) -> list[Line]:
    """Text lines outside tables, in the order PyMuPDF reports them."""
    lines = []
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
                Line(text, max(s["size"] for s in spans), all(_is_bold(s) for s in spans), y0, page.number + 1)
            )
    return lines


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

    def __init__(self, body: float, sizes: list[float], settings: Settings, tables: list[TableBox], page: int):
        self.body, self.sizes, self.settings, self.page = body, sizes, settings, page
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
            self.items.append(Item("table", self.page, text=text, rows=table.rows))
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

    def add_line(self, line: Line) -> None:
        self._emit_tables_before(line.y0)
        level = heading_level(line, self.body, self.sizes, self.settings)
        if level:
            self._add_heading(line, level)
        else:
            self._add_text(line)
        self.prev = line

    def finish(self) -> list[Item]:
        self._close()
        self._emit_tables_before(None)
        return self.items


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


# ------------------------------------------------------------------ the document


def document_title(items: list[Item], name: str) -> str:
    """The first top-level heading in the first two pages, else the file name."""
    for item in items:
        if item.kind == "heading" and item.level == 1 and item.page <= 2:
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
        tables = [find_tables(p) for p in pdf]
        raw = [read_lines(p, t) for p, t in zip(pdf, tables)]
        heights = [p.rect.height for p in pdf]
    drop = repeated_keys(raw, heights, settings)
    pages = [
        [l for l in lines if not (_in_margin(l, h, settings) and _key(l.text) in drop)]
        for lines, h in zip(raw, heights)
    ]
    for lines in pages:
        mark_sentences(lines, settings)
    all_lines = [l for lines in pages for l in lines]
    file_body = body_size(all_lines)
    bodies = [page_body_size(lines, file_body, settings) for lines in pages]
    sizes = sorted(
        {s for lines, b in zip(pages, bodies) for s in heading_sizes(lines, b, settings)}, reverse=True
    )

    items: list[Item] = []
    infos: list[PageInfo] = []
    for number, (lines, boxes, body) in enumerate(zip(pages, tables, bodies), start=1):
        builder = _PageBuilder(body, sizes, settings, boxes, number)
        for line in lines:
            builder.add_line(line)
        items.extend(builder.finish())
        chars = _page_chars(lines, boxes)
        infos.append(PageInfo(number, chars, needs_ocr=chars < settings.ocr_min_chars))
    items = merge_page_breaks(items)
    return Document(name, document_title(items, name), infos, items)
