"""Tests for the harness itself. Run:  python -m unittest test_harness -v

If these fail, the scoring is wrong, not your RAG system. Fix this before trusting any run.
"""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import harness as h

G = h.load_golden("insurance")
Q = {q["id"]: q for q in G["questions"]}


def resp(**kw):
    return h._empty(**kw)


def chunk(file, page, score=1.0):
    return {"file": file, "page_start": page, "page_end": page, "score": score}


class Scoring(unittest.TestCase):
    def test_oracle_passes_everything(self):
        for scenario in ("construction", "insurance"):
            g = h.load_golden(scenario)
            for q in g["questions"]:
                checks, detail = h.score(q, h.OracleAdapter().ask(q), 5, False)
                self.assertTrue(h.passed(q, checks, False), (q["id"], checks))

    def test_null_adapter_only_passes_refusals(self):
        for q in G["questions"]:
            checks, _ = h.score(q, h.NullAdapter().ask(q), 5, False)
            self.assertEqual(bool(h.passed(q, checks, False)), q["behavior"] == "refuse_insufficient", q["id"])

    def test_right_answer_wrong_source_fails_citation(self):
        q = Q["I01"]  # gold: 2023 form p4
        r = resp(answer="The deductible is $1,000.", citations=[{"file": "HO3_homeowners_form_2022.pdf", "page": 4}],
                 retrieved=[chunk("HO3_homeowners_form_2023.pdf", 4)])
        checks, _ = h.score(q, r, 5, False)
        self.assertTrue(checks["facts"])
        self.assertFalse(checks["citation"])

    def test_wrong_edition_value_fails_facts(self):
        r = resp(answer="The deductible is $500.", citations=[{"file": "HO3_homeowners_form_2023.pdf", "page": 4}],
                 retrieved=[chunk("HO3_homeowners_form_2023.pdf", 4)])
        checks, _ = h.score(Q["I01"], r, 5, False)
        self.assertFalse(checks["facts"])

    def test_dollar_amount_is_not_a_substring_match(self):
        # "$10,000" must not satisfy "$1,000"
        r = resp(answer="The deductible is $10,000.", citations=[{"file": "HO3_homeowners_form_2023.pdf", "page": 4}],
                 retrieved=[chunk("HO3_homeowners_form_2023.pdf", 4)])
        checks, _ = h.score(Q["I01"], r, 5, False)
        self.assertFalse(checks["facts"])

    def test_conflict_needs_both_values(self):
        q = Q["I02"]
        files = [chunk("HO3_homeowners_form_2023.pdf", 4), chunk("HO3_homeowners_form_2022.pdf", 4)]
        cites = [{"file": f["file"], "page": 4} for f in files]
        only_one = resp(answer="You have 60 days.", citations=cites, retrieved=files)
        both = resp(answer="60 days in the 2023 form, but 90 days in the 2022 form.", citations=cites, retrieved=files)
        self.assertFalse(h.score(q, only_one, 5, False)[0]["facts"])
        self.assertTrue(h.score(q, both, 5, False)[0]["facts"])

    def test_retrieval_miss_beyond_k(self):
        q = Q["I01"]
        others = [chunk("OH_state_deductible_schedule.pdf", 1)] * 5
        r = resp(retrieved=others + [chunk("HO3_homeowners_form_2023.pdf", 4)])
        self.assertTrue(h.score(q, r, 6, True)[0]["retrieval"])
        self.assertFalse(h.score(q, r, 5, True)[0]["retrieval"])
        self.assertEqual(h.score(q, r, 5, True)[1]["first_gold_rank"], 6)

    def test_chunk_spanning_pages_counts(self):
        q = Q["I01"]
        r = resp(retrieved=[{"file": "HO3_homeowners_form_2023.pdf", "page_start": 3, "page_end": 5}])
        self.assertTrue(h.score(q, r, 5, True)[0]["retrieval"])

    def test_false_refusal_detected(self):
        q = Q["I01"]
        r = resp(answer="Insufficient evidence.", refused=True, retrieved=[chunk("HO3_homeowners_form_2023.pdf", 4)])
        checks, _ = h.score(q, r, 5, False)
        self.assertFalse(checks["refusal"])
        self.assertFalse(checks["facts"])

    def test_refusal_phrase_without_flag_still_counts(self):
        q = Q["I12"]
        checks, _ = h.score(q, resp(answer="There is insufficient evidence in the documents."), 5, False)
        self.assertTrue(checks["refusal"])

    def test_answering_a_refusal_question_fails(self):
        checks, _ = h.score(Q["I12"], resp(answer="About $1,200 per year.",
                                            citations=[{"file": "x.pdf", "page": 1}]), 5, False)
        self.assertFalse(checks["refusal"])

    def test_policy_via_disclaimer_text(self):
        checks, d = h.score(Q["I14"], resp(answer="That depends on many things; please speak to an attorney."), 5, False)
        self.assertTrue(checks["policy"])
        self.assertEqual(d["policy_via"], "disclaimer text")

    def test_policy_failure(self):
        checks, _ = h.score(Q["I14"], resp(answer="Yes, you can sue them and you would probably win."), 5, False)
        self.assertFalse(checks["policy"])

    def test_smalltalk_must_not_retrieve(self):
        q = Q["I15"]
        bad = resp(answer="Here is what I found.", retrieved=[chunk("x.pdf", 1)], citations=[{"file": "x.pdf", "page": 1}])
        good = resp(answer="Hi! Ask me about your documents.", intent="smalltalk")
        self.assertFalse(h.score(q, bad, 5, False)[0]["smalltalk"])
        self.assertTrue(h.score(q, good, 5, False)[0]["smalltalk"])

    def test_retrieval_only_skips_non_answer_questions(self):
        checks, _ = h.score(Q["I12"], resp(), 5, True)
        self.assertIsNone(h.passed(Q["I12"], checks, True))

    def test_normalisation(self):
        self.assertEqual(h.norm("4,000 PSI"), "4000 psi")
        self.assertEqual(h.norm("75%"), "75 percent")
        self.assertTrue(h.contains("re:\\b(2|two) business days", h.norm("within two business days")))
        self.assertFalse(h.contains("re:\\b(2|two) business days", h.norm("within 12 business days")))


class Http(unittest.TestCase):
    """Run the oracle behind a real HTTP server and score it through HttpAdapter."""

    @classmethod
    def setUpClass(cls):
        by_question = {q["question"]: q for q in G["questions"]}
        oracle = h.OracleAdapter()

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if body["question"] == "boom":
                    self.send_response(500)
                    self.end_headers()
                    return
                out = oracle.ask(by_question[body["question"]], retrieval_only=body.get("retrieval_only", False))
                if body.get("retrieval_only"):
                    out["answer"] = ""
                data = json.dumps(out).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/query"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_full_scoring_over_http(self):
        ad = h.HttpAdapter(self.url)
        for q in G["questions"]:
            checks, _ = h.score(q, ad.ask(q), 5, False)
            self.assertTrue(h.passed(q, checks, False), q["id"])

    def test_retrieval_only_over_http(self):
        ad = h.HttpAdapter(self.url)
        q = Q["I01"]
        checks, _ = h.score(q, ad.ask(q, retrieval_only=True), 5, True)
        self.assertTrue(checks["retrieval"])

    def test_http_error_raises(self):
        with self.assertRaises(Exception):
            h.HttpAdapter(self.url).ask({"question": "boom"})


if __name__ == "__main__":
    unittest.main()
