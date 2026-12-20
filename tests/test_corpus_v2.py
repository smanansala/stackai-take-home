"""Chunking checks on the v2 corpora (phase 2b): layouts copied from real public documents.

Each test states what a good chunker does with one layout feature. Tests for behaviour that is not built yet are
marked `defect(...)`: they are expected to fail (strict, so a fix makes them fail until the marker is removed).
"""
import re
from functools import lru_cache
from pathlib import Path

import pytest

from app.chunking import chunk_document
from app.extraction import extract_pdf
from app.settings import Settings

ROOT = Path(__file__).resolve().parent.parent
CON = ROOT / "eval" / "corpus" / "construction_v2"
INS = ROOT / "eval" / "corpus" / "insurance_v2"
SETTINGS = Settings()


def defect(reason):
    return pytest.mark.xfail(strict=True, reason=reason)


@lru_cache(maxsize=None)
def chunks(folder, name):
    path = (CON if folder == "con" else INS) / name
    return tuple(chunk_document(extract_pdf(path, name, SETTINGS), SETTINGS))


def flat(text):
    return re.sub(r"\s+", " ", text).strip()


def with_phrases(folder, name, *phrases):
    return [c for c in chunks(folder, name) if all(p.lower() in flat(c.text).lower() for p in phrases)]


GUIDE = "guide_spec_03_31_00_structural_concrete.pdf"
BOOK = "scaffold_safety_questions_and_answers.pdf"
RULE = "rule_ladder_and_platform_standard.pdf"
F23, F25 = "dwelling_form_2023_edition.pdf", "dwelling_form_2025_edition.pdf"
CMT, HAND = "form_commentary_2025_edition.pdf", "consumer_coverage_guide.pdf"
ALL = [("con", GUIDE), ("con", BOOK), ("con", RULE), ("ins", F23), ("ins", F25), ("ins", CMT), ("ins", HAND)]


# ---------------------------------------------------------------- every file: the size rules still hold
@pytest.mark.parametrize("folder,name", ALL, ids=[n for _, n in ALL])
def test_chunks_stay_within_the_cap_and_have_pages(folder, name):
    cs = chunks(folder, name)
    assert cs
    for c in cs:
        assert c.page_start >= 1 and c.page_end >= c.page_start
        assert len(c.text) / SETTINGS.chars_per_token <= SETTINGS.chunk_cap_tokens + 40


# ---------------------------------------------------------------- facts survive whole
def test_dual_unit_value_and_tolerance_stay_in_one_chunk():
    assert with_phrases("con", GUIDE, "4 inches", "100 mm", "plus or minus", "25 mm")


def test_table_row_keeps_its_frequency_and_test_name():
    assert with_phrases("con", GUIDE, "Compressive strength", "HPS-C39", "100 cubic yards")


def test_qa_bullet_keeps_its_question_context():
    hits = with_phrases("con", BOOK, "42 inches")
    assert hits and any("guardrails" in (c.context + c.text).lower() for c in hits)


def test_diagram_label_is_found_with_its_page():
    hits = with_phrases("con", BOOK, "Toeboard height")
    assert hits and hits[0].page_start == 4


def test_directory_row_keeps_office_and_phone_together():
    assert with_phrases("con", BOOK, "Marlow Workplace Standards", "010-0177")


@defect("D30: body size is one value for the whole file, so body text on a page of larger type becomes headings")
def test_run_in_paragraph_label_stays_with_its_paragraph():
    assert with_phrases("con", RULE, "Paragraph (f)(12)", "1 working day")


@defect("D31: headings are chosen by font size alone, so a large bold key sentence is taken as a heading")
def test_form_proof_of_loss_sentence_is_whole_and_on_the_right_pdf_page():
    for name, days, page in ((F25, "60 days", 5), (F23, "90 days", 5)):
        hits = with_phrases("ins", name, f"signed proof of loss within {days}")
        assert hits, name
        assert hits[0].page_start == page, (name, hits[0].page_start)


def test_form_definition_with_bold_run_in_term_is_whole():
    assert with_phrases("ins", F25, "Vacant", "45 consecutive days", "furniture")


@defect("D31: headings are chosen by font size alone, so a page set in large type is all headings")
def test_large_type_page_is_chunked_as_body_text():
    hits = with_phrases("ins", F25, "emergency repair", "3,000")
    assert hits and hits[0].page_start == 3


def test_x_mark_row_keeps_the_plan_names():
    hits = with_phrases("ins", HAND, "Sewer and drain backup")
    assert hits and all(p in flat(hits[0].text) for p in ("Basic", "Plus", "Premier"))


def test_footnote_text_is_kept():
    assert with_phrases("ins", HAND, "80 percent", "replacement value")


# ---------------------------------------------------------------- layout noise must not reach chunk text
@pytest.mark.parametrize("name,noise", [
    (F25, "PAGE "), (F25, "Form DF-100"), (HAND, "Updated December 2025"),
    pytest.param(CMT, "PRAIRIE MUTUAL FORMS LIBRARY", marks=defect("D32: a footer on every other page is under the half-of-pages rule")),
    pytest.param(CMT, "COMMENTARY ON THE DWELLING FORM", marks=defect("D32: a footer on every other page is under the half-of-pages rule")),
])
def test_footers_do_not_leak_into_chunks(name, noise):
    folder = "con" if name in (GUIDE, BOOK, RULE) else "ins"
    leaks = [c.chunk_index for c in chunks(folder, name) if noise in c.text]
    assert not leaks, leaks


def test_guide_footer_and_running_header_do_not_leak():
    assert not [c for c in chunks("con", GUIDE) if re.search(r"SECTION 03 31 00\s+Page \d", c.text)]
    assert not [c for c in chunks("con", BOOK) if "Scaffold Safety: Questions and Answers" in c.text]


# ---------------------------------------------------------------- layouts that need more than line order
@defect("D27: three-column text is read line by line across columns")
def test_three_column_entry_is_read_down_the_column():
    assert with_phrases("con", RULE, "Type IB ladder", "rated for a working load of 250 pounds")


@defect("D27: three-column text is read line by line across columns")
def test_three_column_clause_stays_whole():
    assert with_phrases("con", RULE, "not accepted for masonry or roofing crews")


@defect("D28: asterisk banner lines become headings")
def test_asterisk_banner_is_not_a_heading():
    for c in chunks("con", GUIDE):
        assert "*****" not in " ".join(c.heading_path)


@pytest.mark.parametrize("folder,name", [
    pytest.param("con", GUIDE, marks=defect("D29: a one-line cover fragment becomes a chunk of its own")),
    ("con", BOOK), ("ins", HAND)])
def test_no_chunk_is_just_a_fragment(folder, name):
    tiny = [c for c in chunks(folder, name) if len(c.text) < 60 and c.kind == "text"]
    assert not tiny, [c.text for c in tiny]


def test_lettered_list_items_stay_with_their_labels():
    hits = with_phrases("con", BOOK, "Medium duty platforms hold 50 pounds per square foot")
    assert hits and "a." in flat(hits[0].text)
