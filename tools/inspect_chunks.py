"""Print the chunks of one or more PDFs, to check chunking by eye.

    python -m tools.inspect_chunks eval/corpus/construction/rfi_log.pdf [--chars 160]
"""
from __future__ import annotations

import argparse
from pathlib import Path

from app.chunking import chunk_document, estimate_tokens
from app.extraction import extract_pdf
from app.settings import load_settings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdfs", nargs="+")
    parser.add_argument("--chars", type=int, default=160, help="characters of text to show per chunk")
    args = parser.parse_args()
    settings = load_settings()
    for path in args.pdfs:
        doc = extract_pdf(Path(path), Path(path).name, settings)
        chunks = chunk_document(doc, settings)
        unreadable = [p.number for p in doc.pages if p.needs_ocr]
        print(f"\n== {doc.name}: title={doc.title!r} pages={len(doc.pages)} chunks={len(chunks)} no-text pages={unreadable}")
        for c in chunks:
            pages = f"p{c.page_start}" if c.page_start == c.page_end else f"p{c.page_start}-{c.page_end}"
            print(f"[{c.chunk_index}] {c.kind:5} {pages:7} {estimate_tokens(c.text, settings):4}t  {c.context}")
            print("      " + c.text[: args.chars].replace("\n", " / "))


if __name__ == "__main__":
    main()
