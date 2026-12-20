#!/usr/bin/env python3
"""Generate the v2 test corpora: six invented PDFs with realistic layouts (see docs/spec.md, phase 2b).

  corpus/construction_v2/   guide specification, safety Q&A booklet, rule text
  corpus/insurance_v2/      two policy editions, commentary, consumer handout

Writes the PDFs, corpus/MANIFEST_v2.json and golden/construction_v2.json, golden/insurance_v2.json.
Deterministic. v1 files are not touched.

Usage:  python generate_corpus_v2.py
Needs:  reportlab, pillow
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from corpus_v2 import construction  # noqa: E402

try:
    from corpus_v2 import insurance  # noqa: E402
except ImportError:  # built in a later step
    insurance = None

OUT = HERE / "corpus"
GOLD = HERE / "golden"


def meta_for(scenario, desc, targets, corpus):
    return dict(scenario=scenario, corpus=corpus, description=desc, targets=targets)


def main():
    manifest = {}
    # construction
    folder = OUT / "construction_v2"
    folder.mkdir(parents=True, exist_ok=True)
    import fitz
    info = {}
    for mod, name in ((construction.guide, construction.GUIDE_FILE), (construction.booklet, construction.BOOK_FILE),
                      (construction.rule, construction.RULE_FILE)):
        scanned = mod(folder / name)
        info[name] = dict(pages=len(fitz.open(folder / name)), scanned_pages=scanned or [])
    manifest["construction_v2"] = info
    gold = meta_for("construction_v2",
                    "Harbor Point v2: a guide specification, a safety Q&A booklet and a rule text, laid out like real public documents.",
                    {"hit_at_k": 0.75, "citation_accuracy": 0.9, "correct_refusal": 0.85, "false_refusal_max": 0.2,
                     "median_latency_s": 4, "p95_latency_s": 6}, "corpus/construction_v2")
    gold["questions"] = construction.questions()
    (GOLD / "construction_v2.json").write_text(json.dumps(gold, indent=1) + "\n")
    if insurance:
        folder = OUT / "insurance_v2"
        folder.mkdir(parents=True, exist_ok=True)
        info = insurance.build_all(folder)
        manifest["insurance_v2"] = info
        gold = meta_for("insurance_v2",
                        "Prairie Mutual v2: two editions of a two-column policy form, a commentary and a consumer handout.",
                        {"hit_at_k": 0.75, "citation_accuracy": 0.92, "correct_refusal": 0.88, "false_refusal_max": 0.2,
                         "median_latency_s": 5, "p95_latency_s": 8}, "corpus/insurance_v2")
        gold["questions"] = insurance.questions()
        (GOLD / "insurance_v2.json").write_text(json.dumps(gold, indent=1) + "\n")
    (OUT / "MANIFEST_v2.json").write_text(json.dumps(manifest, indent=1) + "\n")
    for s, files in manifest.items():
        for f, v in files.items():
            print(f"{s}/{f}: {v['pages']} pages, scanned {v['scanned_pages']}")


if __name__ == "__main__":
    main()
