"""Ingestion: extract, OCR, chunk and store one PDF (D35)."""
from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter
from datetime import datetime, timezone

from .chunking import Chunk, chunk_document
from .extraction import Document, ExtractionError, Item, extract_pdf
from .models import FileStatus
from .ocr import OCRUnavailable, paragraphs, read_pages
from .settings import Settings
from .store import Store


def add_ocr(doc: Document, data: bytes, settings: Settings, reader=read_pages) -> list[int]:
    """Read the pages with no text by OCR and add their paragraphs. Returns the unreadable page numbers."""
    todo = [p.number for p in doc.pages if p.needs_ocr]
    if not todo:
        return []
    try:
        results = reader(data, todo, settings)
    except OCRUnavailable:
        return todo
    unreadable, new_items = [], []
    for number in todo:
        result = results.get(number)
        if result is not None and not result.text.strip():
            continue  # OCR found nothing: a blank, cover or back page, not a failure
        if result is None or result.confidence < settings.ocr_min_confidence:
            unreadable.append(number)
            continue
        doc.pages[number - 1].ocr = True
        new_items += [Item("paragraph", number, text=t) for t in paragraphs(result.text)]
    doc.items = sorted(doc.items + new_items, key=lambda i: i.page)  # stable: keeps order inside a page
    return unreadable


log = logging.getLogger("rag.ingest")


def widest_heading(chunks: list[Chunk], title: str) -> tuple[str, float]:
    """The heading, other than the title, that the most chunks sit under, and their share. A large share is a sign
    that one line was wrongly taken for a high-level heading (D51)."""
    counts = Counter(h for c in chunks for h in set(c.heading_path) if h != title)
    if not counts:
        return "", 0.0
    heading, n = counts.most_common(1)[0]
    return heading, n / len(chunks)


def ingest_pdf(store: Store, name: str, data: bytes, settings: Settings, reader=read_pages) -> FileStatus:
    """Ingest one file into the store (not yet committed). An unchanged file is skipped."""
    sha = hashlib.sha256(data).hexdigest()
    if store.has(name, sha):
        rec = store.files[name]
        return FileStatus(file=name, status="ok", pages=rec["pages"], chunks=rec["chunks"],
                          ocr_pages=rec["ocr_pages"], unreadable_pages=rec["unreadable_pages"])
    try:
        doc = extract_pdf(data, name, settings)
    except ExtractionError as exc:
        return FileStatus(file=name, status="error", error=str(exc))
    unreadable = add_ocr(doc, data, settings, reader)
    stamp = datetime.now(timezone.utc).date().isoformat()
    chunks = chunk_document(doc, settings, ingested_at=stamp)
    heading, share = widest_heading(chunks, doc.title)
    log.info(json.dumps({"event": "headings", "file": name, "chunks": len(chunks), "widest": heading[:80],
                         "share": round(share, 2)}))
    ocr_pages = sum(p.ocr for p in doc.pages)
    store.replace_file(name, dict(sha256=sha, pages=len(doc.pages), chunks=len(chunks), ocr_pages=ocr_pages,
                                  unreadable_pages=unreadable, ingested_at=stamp), chunks)
    return FileStatus(file=name, status="ok", pages=len(doc.pages), chunks=len(chunks), ocr_pages=ocr_pages,
                      unreadable_pages=unreadable,
                      warning="the file is damaged and was repaired, so some text may be missing" if doc.repaired else None)
