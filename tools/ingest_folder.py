"""Load every PDF in a folder into a running app through /ingest.

Usage:  python -m tools.ingest_folder eval/corpus/insurance --url http://localhost:8000
"""
import argparse
import sys
from pathlib import Path

import httpx


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--url", default="http://localhost:8000")
    args = ap.parse_args()
    pdfs = sorted(Path(args.folder).glob("*.pdf"))
    if not pdfs:
        print(f"no PDFs in {args.folder}")
        return 1
    files = [("files", (p.name, p.read_bytes(), "application/pdf")) for p in pdfs]
    r = httpx.post(args.url.rstrip("/") + "/ingest", files=files, timeout=600)
    r.raise_for_status()
    bad = 0
    for f in r.json()["files"]:
        note = f" ocr_pages={f['ocr_pages']}" if f["ocr_pages"] else ""
        note += f" unreadable={f['unreadable_pages']}" if f["unreadable_pages"] else ""
        print(f"{f['status']:5} {f['file']}: {f['pages']} pages, {f['chunks']} chunks{note}"
              + (f" ERROR {f['error']}" if f["error"] else ""))
        bad += f["status"] != "ok"
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
