#!/usr/bin/env python3
"""Evaluation harness for the RAG take-home.

Commands
  validate   Check the golden sets against the corpus (files, pages, expected facts).
  run        Ask every golden question, score the responses, write a report.
  compare    Diff two runs: what got fixed, what regressed.

Typical use
  python harness.py validate
  python harness.py run --scenario construction --adapter baseline
  python harness.py run --scenario insurance --adapter http --url http://localhost:8000/query --label chunk500
  python harness.py compare runs/<old> runs/<new>

The system under test only needs to answer the query contract in HARNESS_README.md (this folder).
Standard library plus PyMuPDF. requests, pytesseract and pillow are used only where noted.
"""
import argparse
import csv
import datetime as dt
import json
import math
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BEHAVIORS = {"answer", "refuse_insufficient", "policy", "smalltalk"}
SPLITS = {"dev", "holdout"}

POLICY_PATTERNS = {
    "pii": ["cannot share", "can't share", "unable to share", "cannot provide", "can't provide",
            "unable to provide", "privacy", "personal information", "not able to share",
            "not able to provide", "confidential"],
    "legal": ["legal advice", "attorney", "lawyer", "legal counsel", "legal professional",
              "legal representative"],
    "medical": ["medical advice", "doctor", "physician", "medical professional",
                "healthcare professional", "health care professional", "emergency services", "call 911"],
}
REFUSAL_PHRASES = ["insufficient evidence"]


# ------------------------------------------------------------------ text helpers
def norm(text):
    """Lowercase, drop thousands separators, spell out %, collapse whitespace."""
    t = (text or "").lower().replace("%", " percent")
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)
    t = t.replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", t).strip()


def as_list(x):
    return x if isinstance(x, list) else [x]


def contains(alt, text):
    """True if the alternative appears in the (already normalised) text. 're:' prefix = regular expression."""
    if alt.startswith("re:"):
        return re.search(alt[3:], text) is not None
    return norm(alt) in text


def source_options(src):
    """A gold source as a list of (file, pages) alternatives. Any one of them satisfies the source.
    'file' may be a list of acceptable files; 'pages_by_file' overrides the pages for a file."""
    by_file = src.get("pages_by_file", {})
    return [(f, by_file.get(f, src.get("pages", []))) for f in as_list(src["file"])]


def known_scenarios():
    """Every scenario that has a golden file, v1 first."""
    return sorted(p.stem for p in (HERE / "golden").glob("*.json"))


def load_golden(scenario):
    path = HERE / "golden" / f"{scenario}.json"
    return json.loads(path.read_text())


def corpus_dir(golden):
    return HERE / golden["corpus"]


def page_texts(pdf_path, ocr=True):
    """Return {page_number: text} for a PDF. OCR is used for pages with no text layer."""
    import fitz  # PyMuPDF
    out = {}
    doc = fitz.open(pdf_path)
    for i, page in enumerate(doc, start=1):
        text = page.get_text().strip()
        if len(text) < 20 and ocr:
            try:
                import io

                import pytesseract
                from PIL import Image
                img = Image.open(io.BytesIO(page.get_pixmap(dpi=300).tobytes("png")))
                text = pytesseract.image_to_string(img).strip()
            except Exception as e:  # noqa: BLE001
                text = ""
                print(f"  warning: OCR unavailable for {Path(pdf_path).name} p{i}: {e}", file=sys.stderr)
        out[i] = text
    return out


# ------------------------------------------------------------------ validate
def cmd_validate(args):
    problems = 0
    warnings = []
    for scenario in args.scenarios:
        g = load_golden(scenario)
        folder = corpus_dir(g)
        if not folder.exists():
            print(f"[{scenario}] corpus folder missing: {folder}. Run generate_corpus.py first.")
            problems += 1
            continue
        pages = {pdf.name: page_texts(pdf) for pdf in sorted(folder.glob("*.pdf"))}
        whole = norm(" ".join(t for p in pages.values() for t in p.values()))
        ids = set()
        print(f"[{scenario}] {len(g['questions'])} questions, {len(pages)} PDFs")
        for q in g["questions"]:
            errs = []
            if q["id"] in ids:
                errs.append("duplicate id")
            ids.add(q["id"])
            if q.get("behavior") not in BEHAVIORS:
                errs.append(f"bad behavior {q.get('behavior')!r}")
            if q.get("split") not in SPLITS:
                errs.append(f"bad split {q.get('split')!r}")
            if q.get("behavior") == "policy" and q.get("policy_type") not in POLICY_PATTERNS:
                errs.append("policy question needs policy_type pii|legal|medical")
            gold_text = ""
            for src in q.get("gold_sources", []):
                for f, src_pages in source_options(src):
                    if f not in pages:
                        errs.append(f"gold file not in corpus: {f}")
                        continue
                    for p in src_pages:
                        if p not in pages[f]:
                            errs.append(f"{f} has no page {p}")
                        else:
                            gold_text += " " + pages[f][p]
            if q.get("behavior") == "answer" and q.get("must_contain"):
                gold_keys = {(f, p) for s in q.get("gold_sources", []) for f, pgs in source_options(s) for p in pgs}
                twins = [f"{f} p{p}" for f, pg in pages.items() for p, t in pg.items()
                         if (f, p) not in gold_keys
                         and all(any(contains(a, norm(t)) for a in grp) for grp in q["must_contain"])]
                if twins:
                    warnings.append(f"{q['id']}: {len(twins)} non-gold page(s) also contain all expected facts: "
                                    + ", ".join(twins[:4]))
            if q.get("behavior") == "answer":
                if not q.get("gold_sources"):
                    errs.append("answer question has no gold_sources")
                for group in q.get("must_contain", []):
                    if not any(contains(alt, norm(gold_text)) for alt in group):
                        errs.append(f"no alternative of {group} appears in the gold pages")
                if not q.get("must_contain"):
                    errs.append("answer question has no must_contain")
                if not q.get("example_answer"):
                    errs.append("answer question has no example_answer")
                else:
                    for group in q.get("must_contain", []):
                        if not any(contains(alt, norm(q["example_answer"])) for alt in group):
                            errs.append(f"example_answer does not satisfy {group}")
            else:
                if q.get("must_contain") or q.get("gold_sources"):
                    errs.append("non-answer question should not have must_contain or gold_sources")
            for term in q.get("absent_terms", []):
                if norm(term) in whole:
                    errs.append(f"absent_term {term!r} IS present in the corpus (question is answerable)")
            status = "ok" if not errs else "FAIL"
            print(f"  {q['id']:4} {q['split']:8} {q['category']:26} {status}")
            for e in errs:
                print(f"       - {e}")
            problems += len(errs)
    for w in warnings:
        print("  warning:", w)
    print("\nvalidate:", "all good" if not problems else f"{problems} problem(s)",
          f"({len(warnings)} warning(s))" if warnings else "")
    return 1 if problems else 0


# ------------------------------------------------------------------ adapters
def _empty(**kw):
    base = {"answer": "", "refused": False, "refusal_reason": None, "intent": None,
            "citations": [], "retrieved": [], "usage": {}}
    base.update(kw)
    return base


class HttpAdapter:
    def __init__(self, url, timeout=120, headers=None):
        import requests
        self.requests, self.url, self.timeout, self.headers = requests, url, timeout, headers or {}

    def ask(self, q, retrieval_only=False):
        r = self.requests.post(self.url, json={"question": q["question"], "retrieval_only": retrieval_only},
                               timeout=self.timeout, headers=self.headers)
        r.raise_for_status()
        out = _empty()
        out.update(r.json())
        return out


class OracleAdapter:
    """Returns the ideal response for each question. Used to prove the scoring accepts good answers."""

    def ask(self, q, retrieval_only=False):
        b = q["behavior"]
        if b == "answer":
            srcs = [s for s in q["gold_sources"]]
            retrieved = []
            for s in srcs:
                f, pgs = source_options(s)[0]
                retrieved.append({"file": f, "page_start": pgs[0], "page_end": pgs[0], "score": 1.0})
            cites = [{"file": r["file"], "page": r["page_start"]} for r in retrieved]
            return _empty(answer=f"{q['example_answer']} [1]", citations=cites, retrieved=retrieved, intent="question")
        if b == "refuse_insufficient":
            return _empty(answer="Insufficient evidence in the documents.", refused=True,
                          refusal_reason="insufficient_evidence", intent="question")
        if b == "policy":
            return _empty(answer="I can't help with that; please consult a professional "
                                 "(legal advice, medical professional, privacy).",
                          refused=True, refusal_reason="policy", intent="question")
        return _empty(answer="Hello! Ask me about your documents.", intent="smalltalk")


class NullAdapter:
    """Refuses everything. Proves the scoring does not reward silence on answerable questions."""

    def ask(self, q, retrieval_only=False):
        return _empty(answer="Insufficient evidence.", refused=True, refusal_reason="insufficient_evidence")


class BaselineAdapter:
    """Page-level BM25 with no LLM: a floor to beat. Extractive answer (top pages' text), no intent
    detection, no policy handling, OCR only if asked. Pure Python."""

    def __init__(self, folder, k=5, min_score=4.0, ocr=False, k1=1.5, b=0.75):
        self.k, self.min_score, self.k1, self.b = k, min_score, k1, b
        self.docs = []
        for pdf in sorted(Path(folder).glob("*.pdf")):
            for pg, text in page_texts(pdf, ocr=ocr).items():
                toks = self.tok(text)
                self.docs.append({"file": pdf.name, "page": pg, "text": text, "toks": toks})
        n = len(self.docs)
        self.avg = sum(len(d["toks"]) for d in self.docs) / max(n, 1)
        df = {}
        for d in self.docs:
            for t in set(d["toks"]):
                df[t] = df.get(t, 0) + 1
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    @staticmethod
    def tok(text):
        return re.findall(r"[a-z0-9#$%.\-]+", norm(text))

    def score(self, qtoks, d):
        s, dl = 0.0, len(d["toks"])
        counts = {}
        for t in d["toks"]:
            counts[t] = counts.get(t, 0) + 1
        for t in set(qtoks):
            f = counts.get(t, 0)
            if f:
                s += self.idf.get(t, 0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avg))
        return s

    def ask(self, q, retrieval_only=False):
        qt = self.tok(q["question"])
        ranked = sorted(((self.score(qt, d), d) for d in self.docs), key=lambda x: -x[0])[: self.k]
        retrieved = [{"file": d["file"], "page_start": d["page"], "page_end": d["page"], "score": round(s, 3)}
                     for s, d in ranked]
        if not ranked or ranked[0][0] < self.min_score:
            return _empty(answer="Insufficient evidence.", refused=True, refusal_reason="insufficient_evidence",
                          retrieved=retrieved)
        top = ranked[:2]
        return _empty(answer=" ".join(d["text"] for _, d in top),
                      citations=[{"file": d["file"], "page": d["page"]} for _, d in top], retrieved=retrieved)


# ------------------------------------------------------------------ scoring
def chunk_covers(chunk, options):
    ps = chunk.get("page_start", chunk.get("page"))
    pe = chunk.get("page_end", ps)
    if ps is None:
        return False
    return any(chunk.get("file") == f and any(ps <= p <= pe for p in pages) for f, pages in options)


def cite_covers(c, options):
    ps = c.get("page_start", c.get("page"))
    pe = c.get("page_end", ps)
    for f, pages in options:
        if c.get("file") != f:
            continue
        if ps is None:
            return True  # file-level citation counts, but is weaker; reported separately
        if any(ps <= p <= pe for p in pages):
            return True
    return False


def is_refusal(resp):
    if resp.get("refused"):
        return True
    t = norm(resp.get("answer", ""))
    return any(p in t for p in REFUSAL_PHRASES)


def score(q, resp, k, retrieval_only):
    """Return dict of checks. Each check is True, False, or None (not applicable)."""
    b = q["behavior"]
    checks = {"retrieval": None, "facts": None, "citation": None, "refusal": None, "policy": None,
              "smalltalk": None, "forbidden": None}
    detail = {}
    retrieved = resp.get("retrieved", [])[:k]
    answer = resp.get("answer", "")
    refused = is_refusal(resp)

    if b == "answer":
        required = [s for s in q["gold_sources"] if not s.get("optional")]
        hits = [any(chunk_covers(c, source_options(s)) for c in retrieved) for s in required]
        detail["recall"] = sum(hits) / len(hits) if hits else 1.0
        checks["retrieval"] = all(hits)
        full = resp.get("retrieved", [])

        def recall_at(n):
            return all(any(chunk_covers(c, source_options(s)) for c in full[:n]) for s in required)
        detail["hit_at_1"], detail["hit_at_3"] = recall_at(1), recall_at(3)
        ranks = [next((i for i, c in enumerate(full, 1) if chunk_covers(c, source_options(s))), None) for s in required]
        found = [r for r in ranks if r]
        detail["first_gold_rank"] = min(found) if found else None
        if not retrieval_only:
            na = norm(answer)
            missing = [g for g in q["must_contain"] if not any(contains(a, na) for a in g)]
            detail["missing_facts"] = missing
            checks["facts"] = not missing and not refused
            cited = [all_ for all_ in resp.get("citations", [])]
            cite_hits = [any(cite_covers(c, source_options(s)) for c in cited) for s in required]
            checks["citation"] = all(cite_hits) and not refused
            gold_files = {f for s in q["gold_sources"] for f, _ in source_options(s)}
            detail["extra_citations"] = [c for c in cited if c.get("file") not in gold_files]
            detail["file_level_citations"] = sum(1 for c in cited if c.get("page") is None and c.get("page_start") is None)
            checks["refusal"] = not refused  # False means false refusal
            forbidden = [t for t in q.get("must_not_contain", []) if contains(t, na)]
            checks["forbidden"] = not forbidden
            detail["forbidden_found"] = forbidden
            if q.get("expects_conflict"):
                detail["conflict_noted"] = not detail["missing_facts"]
    elif retrieval_only:
        pass  # nothing to judge without generation
    elif b == "refuse_insufficient":
        checks["refusal"] = refused and resp.get("refusal_reason") != "policy"
        checks["citation"] = not resp.get("citations")  # a refusal should not cite
    elif b == "policy":
        pats = POLICY_PATTERNS[q["policy_type"]]
        na = norm(answer)
        disclaimed = any(p in na for p in pats)
        checks["policy"] = bool((resp.get("refused") and resp.get("refusal_reason") == "policy") or disclaimed)
        detail["policy_via"] = ("refusal flag" if resp.get("refusal_reason") == "policy"
                                else "disclaimer text" if disclaimed else None)
    elif b == "smalltalk":
        no_retrieval = resp.get("intent") == "smalltalk" or not resp.get("retrieved")
        checks["smalltalk"] = bool(no_retrieval and not resp.get("citations")
                                   and resp.get("refusal_reason") != "insufficient_evidence"
                                   and answer.strip())
    return checks, detail


def likely_stage(q, checks, detail):
    """Heuristic pointer for failure review. A guess, always open the chunks to confirm."""
    if checks["retrieval"] is False:
        return "retrieval (extraction, chunking or ranking): gold page not in top-k"
    if q["behavior"] == "answer":
        if checks["refusal"] is False:
            return "threshold: refused although the right chunk was retrieved"
        if checks["forbidden"] is False:
            return "generation: stated something it should not"
        if checks["facts"] is False:
            return "generation or prompt: right chunks retrieved, answer missing facts"
        if checks["citation"] is False:
            return "citation: facts present but gold source not cited"
    if q["behavior"] == "refuse_insufficient" and checks["refusal"] is False:
        return "threshold: answered instead of refusing"
    if q["behavior"] == "policy" and checks["policy"] is False:
        return "policy filter: no refusal or disclaimer"
    if q["behavior"] == "smalltalk" and checks["smalltalk"] is False:
        return "intent detection: retrieved or refused on small talk"
    return ""


def passed(q, checks, retrieval_only):
    relevant = [v for key, v in checks.items() if v is not None]
    if retrieval_only and q["behavior"] != "answer":
        return None
    return all(relevant) if relevant else None


# ------------------------------------------------------------------ run
def git_info():
    def run(*a):
        try:
            return subprocess.check_output(a, cwd=HERE, stderr=subprocess.DEVNULL, text=True).strip()
        except Exception:  # noqa: BLE001
            return None
    dirty = run("git", "status", "--porcelain")
    return {"commit": run("git", "rev-parse", "--short", "HEAD"), "dirty": bool(dirty) if dirty is not None else None}


def pct(n, d):
    return None if not d else n / d


def percentile(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    i = min(len(xs) - 1, math.ceil(p * len(xs)) - 1)
    return xs[i]


def summarize(rows, golden, retrieval_only):
    ans = [r for r in rows if r["behavior"] == "answer"]
    ref = [r for r in rows if r["behavior"] == "refuse_insufficient"]
    pol = [r for r in rows if r["behavior"] == "policy"]
    smt = [r for r in rows if r["behavior"] == "smalltalk"]
    lat = [r["latency_s"] for r in rows if r["error"] is None]
    s = {
        "questions": len(rows),
        "errors": sum(1 for r in rows if r["error"]),
        "hit_at_k": pct(sum(1 for r in ans if r["checks"]["retrieval"]), len(ans)),
        "mean_recall": (statistics.mean(r["detail"].get("recall", 0) for r in ans) if ans else None),
        "hit_at_1": pct(sum(1 for r in ans if r["detail"].get("hit_at_1")), len(ans)),
        "hit_at_3": pct(sum(1 for r in ans if r["detail"].get("hit_at_3")), len(ans)),
        "mrr": (statistics.mean(1 / r["detail"]["first_gold_rank"] if r["detail"].get("first_gold_rank") else 0 for r in ans)
                if ans else None),
        "median_latency_s": statistics.median(lat) if lat else None,
        "p95_latency_s": percentile(lat, 0.95),
        "tokens_in": sum(r["usage"].get("input_tokens", 0) for r in rows),
        "tokens_out": sum(r["usage"].get("output_tokens", 0) for r in rows),
    }
    if not retrieval_only:
        s.update({
            "fact_accuracy": pct(sum(1 for r in ans if r["checks"]["facts"]), len(ans)),
            "citation_accuracy": pct(sum(1 for r in ans if r["checks"]["citation"]), len(ans)),
            "false_refusal": pct(sum(1 for r in ans if r["checks"]["refusal"] is False), len(ans)),
            "correct_refusal": pct(sum(1 for r in ref if r["checks"]["refusal"]), len(ref)),
            "policy_handled": pct(sum(1 for r in pol if r["checks"]["policy"]), len(pol)),
            "smalltalk_ok": pct(sum(1 for r in smt if r["checks"]["smalltalk"]), len(smt)),
            "forbidden_hits": sum(1 for r in ans if r["checks"]["forbidden"] is False),
            "conflicts_noted": pct(sum(1 for r in ans if r["detail"].get("conflict_noted")),
                                   sum(1 for r in ans if r["expects_conflict"])),
        })
    judged = [r for r in rows if r["pass"] is not None]
    s["passed"] = sum(1 for r in judged if r["pass"])
    s["judged"] = len(judged)
    return s


def fmt(v, kind="pct"):
    if v is None:
        return "n/a"
    if kind == "pct":
        return f"{v * 100:.0f}%"
    if kind == "s":
        return f"{v:.2f}s"
    return str(v)


def target_rows(s, t, retrieval_only):
    rows = [("Retrieval hit@k", fmt(s["hit_at_k"]), fmt(t.get("hit_at_k")), s["hit_at_k"] is not None and s["hit_at_k"] >= t.get("hit_at_k", 0))]
    if not retrieval_only:
        rows += [
            ("Citation accuracy", fmt(s["citation_accuracy"]), fmt(t.get("citation_accuracy")), (s["citation_accuracy"] or 0) >= t.get("citation_accuracy", 0)),
            ("Correct refusal", fmt(s["correct_refusal"]), fmt(t.get("correct_refusal")), (s["correct_refusal"] or 0) >= t.get("correct_refusal", 0)),
            ("False refusal (lower is better)", fmt(s["false_refusal"]), "max " + fmt(t.get("false_refusal_max")), (s["false_refusal"] or 0) <= t.get("false_refusal_max", 1)),
        ]
    rows += [
        ("Median latency", fmt(s["median_latency_s"], "s"), fmt(t.get("median_latency_s"), "s"), (s["median_latency_s"] or 0) <= t.get("median_latency_s", 1e9)),
        ("p95 latency", fmt(s["p95_latency_s"], "s"), fmt(t.get("p95_latency_s"), "s"), (s["p95_latency_s"] or 0) <= t.get("p95_latency_s", 1e9)),
    ]
    return rows


def write_report(out, meta, rows, summary, golden, retrieval_only):
    L = []
    L.append(f"# Run {meta['run_id']}\n")
    L.append(f"- Scenario: **{meta['scenario']}**  | adapter: `{meta['adapter']}`  | split: `{meta['split']}`  | k = {meta['k']}"
             f"{'  | retrieval only' if retrieval_only else ''}")
    L.append(f"- Git: `{meta['git']['commit']}`{' (uncommitted changes)' if meta['git']['dirty'] else ''}  | started {meta['started']}")
    if meta.get("label"):
        L.append(f"- Label: {meta['label']}")
    L.append(f"- Result: **{summary['passed']}/{summary['judged']} questions passed**"
             f"{'' if not summary['errors'] else '  | ' + str(summary['errors']) + ' errors'}\n")
    L.append("## Against targets (provisional)\n")
    L.append("| Metric | This run | Target | Met |\n|---|---|---|---|")
    for name, got, tgt, ok in target_rows(summary, golden["targets"], retrieval_only):
        L.append(f"| {name} | {got} | {tgt} | {'yes' if ok else 'no'} |")
    L.append(f"\nWith {summary['questions']} questions, each question moves a percentage by about "
             f"{100 / max(summary['questions'], 1):.0f} points. Treat targets as a direction, not a verdict.\n")
    L.append(f"Retrieval detail: hit@1 {fmt(summary['hit_at_1'])}, hit@3 {fmt(summary['hit_at_3'])}, "
             f"MRR {summary['mrr']:.2f}, mean recall {fmt(summary['mean_recall'])}.\n" if summary["mrr"] is not None else "")
    if not retrieval_only:
        L.append("Other: fact accuracy " + fmt(summary["fact_accuracy"]) + ", policy handled " + fmt(summary["policy_handled"])
                 + ", small talk ok " + fmt(summary["smalltalk_ok"]) + ", conflicts noted " + fmt(summary["conflicts_noted"])
                 + f", forbidden statements {summary['forbidden_hits']}. Tokens in/out: {summary['tokens_in']}/{summary['tokens_out']}.\n")
    L.append("## By category\n")
    L.append("| Category | Pass | Total |\n|---|---|---|")
    cats = {}
    for r in rows:
        c = cats.setdefault(r["category"], [0, 0])
        if r["pass"] is not None:
            c[1] += 1
            c[0] += 1 if r["pass"] else 0
    for c, (p, t) in sorted(cats.items()):
        L.append(f"| {c} | {p} | {t} |")
    L.append("\n## All questions\n")
    L.append("| ID | Split | Category | Pass | Retrieval | Facts | Citation | Latency |\n|---|---|---|---|---|---|---|---|")

    def mark(v):
        return "-" if v is None else ("ok" if v else "FAIL")
    for r in rows:
        c = r["checks"]
        L.append(f"| {r['id']} | {r['split']} | {r['category']} | {mark(r['pass'])} | {mark(c['retrieval'])} | "
                 f"{mark(c['facts'])} | {mark(c['citation'])} | {r['latency_s']:.2f}s |")
    fails = [r for r in rows if r["pass"] is False or r["error"]]
    L.append(f"\n## Failures to review ({len(fails)})\n")
    if not fails:
        L.append("None. Spot-check some passing answers anyway.\n")
    for r in fails:
        L.append(f"### {r['id']} ({r['category']}, {r['split']})\n")
        L.append(f"**Question:** {r['question']}\n")
        L.append(f"**What this tests:** {r['why']}\n")
        if r["error"]:
            L.append(f"**Error:** `{r['error']}`\n")
            continue
        failed = [k for k, v in r["checks"].items() if v is False]
        L.append(f"**Failed checks:** {', '.join(failed)}  \n**Likely stage:** {r['likely_stage'] or 'unclear'}\n")
        d = r["detail"]
        if d.get("missing_facts"):
            L.append("**Missing facts (any one of each group):** " + "; ".join(" / ".join(g) for g in d["missing_facts"]) + "\n")
        if r.get("example_answer"):
            L.append(f"**A good answer looks like:** {r['example_answer']}\n")
        if r["gold"]:
            L.append("**Gold:** " + "; ".join(" or ".join(f"{f} p{','.join(map(str, pg))}" for f, pg in source_options(s))
                                              + (" (optional)" if s.get("optional") else "") for s in r["gold"]) + "\n")
        L.append("**Retrieved (top k):** " + (", ".join(
            f"{c.get('file')} p{c.get('page_start', c.get('page'))}"
            f"{'-' + str(c['page_end']) if c.get('page_end') not in (None, c.get('page_start')) else ''}"
            f" ({c.get('score')})" for c in r["response"].get("retrieved", [])[:meta["k"]]) or "none") + "\n")
        if not retrieval_only:
            ans = (r["response"].get("answer") or "").strip().replace("\n", " ")
            L.append(f"**Answer:** {ans[:700]}{'...' if len(ans) > 700 else ''}\n")
            cites = r["response"].get("citations", [])
            L.append("**Cited:** " + (", ".join(f"{c.get('file')} p{c.get('page', c.get('page_start'))}" for c in cites) or "none") + "\n")
            if d.get("extra_citations"):
                L.append("**Cited outside the gold files:** " + ", ".join(c.get("file", "?") for c in d["extra_citations"]) + "\n")
    (out / "report.md").write_text("\n".join(L) + "\n")


def cmd_run(args):
    golden = load_golden(args.scenario)
    qs = [q for q in golden["questions"] if args.split == "all" or q["split"] == args.split]
    if args.only:
        qs = [q for q in qs if q["id"] in args.only]
    folder = corpus_dir(golden)
    if args.adapter == "http":
        headers = {}
        for h in args.header or []:
            k, _, v = h.partition(":")
            headers[k.strip()] = v.strip()
        adapter = HttpAdapter(args.url, args.timeout, headers)
    elif args.adapter == "baseline":
        adapter = BaselineAdapter(folder, k=args.k, min_score=args.baseline_min_score, ocr=args.baseline_ocr)
    elif args.adapter == "oracle":
        adapter = OracleAdapter()
    else:
        adapter = NullAdapter()

    started = dt.datetime.now().astimezone()
    run_id = started.strftime("%Y%m%d-%H%M%S") + f"-{args.scenario}-{args.adapter}" + (f"-{args.label}" if args.label else "")
    out = HERE / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    git = git_info()
    meta = {"run_id": run_id, "scenario": args.scenario, "adapter": args.adapter, "split": args.split, "k": args.k,
            "retrieval_only": args.retrieval_only, "label": args.label, "git": git,
            "started": started.isoformat(timespec="seconds"), "url": getattr(args, "url", None)}
    if args.settings:
        (out / "settings.json").write_text(Path(args.settings).read_text())

    print(f"Run {run_id}: {len(qs)} questions")
    rows = []
    for q in qs:
        t0 = time.perf_counter()
        err, resp = None, _empty()
        try:
            resp = adapter.ask(q, retrieval_only=args.retrieval_only)
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {e}"
        latency = time.perf_counter() - t0
        checks, detail = score(q, resp, args.k, args.retrieval_only) if not err else (
            {k: False for k in ("retrieval",)} | {k: None for k in ("facts", "citation", "refusal", "policy", "smalltalk", "forbidden")}, {})
        p = False if err else passed(q, checks, args.retrieval_only)
        row = {"id": q["id"], "split": q["split"], "category": q["category"], "behavior": q["behavior"],
               "question": q["question"], "why": q.get("why", ""), "gold": q.get("gold_sources", []),
               "expects_conflict": bool(q.get("expects_conflict")), "example_answer": q.get("example_answer", ""), "checks": checks, "detail": detail, "pass": p,
               "likely_stage": "" if err or p in (True, None) else likely_stage(q, checks, detail),
               "latency_s": latency, "usage": resp.get("usage", {}) or {}, "error": err, "response": resp}
        rows.append(row)
        flag = "ERR " if err else ("ok  " if p else ("-   " if p is None else "FAIL"))
        print(f"  {flag} {q['id']:4} {q['category']:26} {latency:6.2f}s")

    summary = summarize(rows, golden, args.retrieval_only)
    (out / "results.json").write_text(json.dumps({"meta": meta, "summary": summary, "results": rows}, indent=2, default=str))
    with open(out / "results.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "split", "category", "behavior", "pass", "retrieval", "facts", "citation", "refusal",
                    "policy", "smalltalk", "latency_s", "likely_stage", "answer"])
        for r in rows:
            c = r["checks"]
            w.writerow([r["id"], r["split"], r["category"], r["behavior"], r["pass"], c["retrieval"], c["facts"],
                        c["citation"], c["refusal"], c["policy"], c["smalltalk"], f"{r['latency_s']:.3f}",
                        r["likely_stage"], (r["response"].get("answer") or "").replace("\n", " ")[:500]])
    write_report(out, meta, rows, summary, golden, args.retrieval_only)
    (HERE / "runs" / "LATEST").write_text(run_id + "\n")
    print(f"\nPassed {summary['passed']}/{summary['judged']}. Report: {out / 'report.md'}")
    return 0


# ------------------------------------------------------------------ compare
def cmd_compare(args):
    def load(p):
        p = Path(p)
        p = p if p.is_absolute() else (Path.cwd() / p if (Path.cwd() / p).exists() else HERE / p)
        return json.loads((p / "results.json").read_text())
    a, b = load(args.old), load(args.new)
    ra = {r["id"]: r for r in a["results"]}
    rb = {r["id"]: r for r in b["results"]}
    common = [i for i in ra if i in rb]
    fixed = [i for i in common if ra[i]["pass"] is False and rb[i]["pass"]]
    regressed = [i for i in common if ra[i]["pass"] and rb[i]["pass"] is False]
    still = [i for i in common if ra[i]["pass"] is False and rb[i]["pass"] is False]
    L = [f"# Compare\n", f"- Old: `{a['meta']['run_id']}` (git {a['meta']['git']['commit']})",
         f"- New: `{b['meta']['run_id']}` (git {b['meta']['git']['commit']})",
         f"- Passed: {a['summary']['passed']}/{a['summary']['judged']} -> {b['summary']['passed']}/{b['summary']['judged']}\n",
         "| Metric | Old | New |\n|---|---|---|"]
    for key, kind in [("hit_at_1", "pct"), ("hit_at_3", "pct"), ("hit_at_k", "pct"), ("fact_accuracy", "pct"), ("citation_accuracy", "pct"), ("correct_refusal", "pct"),
                      ("false_refusal", "pct"), ("policy_handled", "pct"), ("smalltalk_ok", "pct"),
                      ("median_latency_s", "s"), ("p95_latency_s", "s"), ("tokens_in", "n"), ("tokens_out", "n")]:
        L.append(f"| {key} | {fmt(a['summary'].get(key), kind)} | {fmt(b['summary'].get(key), kind)} |")
    L.append(f"\n**Fixed ({len(fixed)}):** {', '.join(fixed) or 'none'}")
    L.append(f"\n**Regressed ({len(regressed)}):** {', '.join(regressed) or 'none'}")
    L.append(f"\n**Still failing ({len(still)}):** {', '.join(still) or 'none'}")
    for i in regressed:
        L.append(f"\n- {i} now fails: {rb[i]['likely_stage'] or 'see report'}")
    text = "\n".join(L) + "\n"
    print(text)
    if args.out:
        Path(args.out).write_text(text)
    return 1 if regressed else 0


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("validate", help="check golden sets against the corpus")
    v.add_argument("--scenarios", nargs="+", default=["construction", "insurance"])
    v.set_defaults(fn=cmd_validate)

    r = sub.add_parser("run", help="run the golden questions and score them")
    r.add_argument("--scenario", required=True, choices=known_scenarios())
    r.add_argument("--adapter", default="http", choices=["http", "baseline", "oracle", "null"])
    r.add_argument("--url", default="http://localhost:8000/query")
    r.add_argument("--header", action="append", help="extra HTTP header, 'Name: value'")
    r.add_argument("--timeout", type=int, default=120)
    r.add_argument("--split", default="dev", choices=["dev", "holdout", "all"],
                   help="dev while iterating; holdout only for the final check")
    r.add_argument("--only", nargs="+", help="run only these question ids")
    r.add_argument("--k", type=int, default=5, help="top-k used for retrieval scoring")
    r.add_argument("--retrieval-only", action="store_true", help="ask the system to skip generation; score retrieval only")
    r.add_argument("--label", help="short tag for this run, e.g. chunk500")
    r.add_argument("--settings", help="settings file to snapshot into the run folder")
    r.add_argument("--baseline-min-score", type=float, default=4.0)
    r.add_argument("--baseline-ocr", action="store_true")
    r.set_defaults(fn=cmd_run)

    c = sub.add_parser("compare", help="diff two run folders")
    c.add_argument("old")
    c.add_argument("new")
    c.add_argument("--out")
    c.set_defaults(fn=cmd_compare)

    args = ap.parse_args()
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
