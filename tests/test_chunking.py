import pytest

from app.chunking import (
    chunk_document,
    context_prefix,
    document_info,
    estimate_tokens,
    hard_split,
    split_sentences,
    table_groups,
)
from app.extraction import Document, Item, PageInfo
from app.settings import Settings

SMALL = Settings(chunk_target_tokens=50, chunk_cap_tokens=60, chunk_overlap_tokens=12)


def doc(items, pages=3, title="Test Doc", ocr_pages=()):
    infos = [PageInfo(n, 100, False, ocr=n in ocr_pages) for n in range(1, pages + 1)]
    return Document("test.pdf", title, infos, items)


def para(text, page=1, page_end=None):
    return Item("paragraph", page, text=text, page_end=page_end or page)


def head(text, level=2, page=1):
    return Item("heading", page, text=text, level=level)


def table(rows, page=1):
    return Item("table", page, text="\n".join(" | ".join(r) for r in rows), rows=rows)


def sentences(n, prefix="Sentence"):
    """n distinct sentences of about 8 tokens each."""
    return " ".join(f"{prefix} number {i} says something short." for i in range(n))


def tokens(chunk, settings=SMALL):
    return estimate_tokens(chunk.text, settings)


# ------------------------------------------------------------------- sentences


def test_sentences_split_but_keep_abbreviations_and_list_markers():
    text = "1. Definitions. In this form, No. 5 applies. See Sec. 4.2 for more. It costs $5."
    assert split_sentences(text) == [
        "1. Definitions.",
        "In this form, No. 5 applies.",
        "See Sec. 4.2 for more.",
        "It costs $5.",
    ]


def test_clause_numbers_are_not_split():
    assert split_sentences("Clause 3.4.1 applies here. Next one.") == ["Clause 3.4.1 applies here.", "Next one."]


def test_hard_split_respects_the_limit_and_keeps_all_words():
    words = " ".join(f"word{i}" for i in range(200))
    pieces = hard_split(words, 20, SMALL)
    assert all(estimate_tokens(p, SMALL) <= 20 for p in pieces)
    assert " ".join(pieces) == words


# --------------------------------------------------------------------- packing


def test_small_section_is_one_chunk_with_page_and_path():
    chunks = chunk_document(doc([head("Part 1"), para("Short clause one."), para("Short clause two.", 2)]), SMALL)
    assert len(chunks) == 1
    c = chunks[0]
    assert (c.page_start, c.page_end) == (1, 2)
    assert c.heading_path == ["Part 1"] and c.kind == "text"
    assert c.text == "Short clause one.\nShort clause two."


def test_chunk_never_crosses_a_heading():
    items = [head("A"), para("Alpha text here."), head("B"), para("Beta text here.")]
    chunks = chunk_document(doc(items), SMALL)
    assert [c.heading_path for c in chunks] == [["A"], ["B"]]
    assert "Beta" not in chunks[0].text and "Alpha" not in chunks[1].text


def test_nested_headings_build_a_path_and_a_sibling_replaces_its_sibling():
    items = [
        head("Title", 1), head("Part 1", 2), para("One."), head("Part 2", 2), para("Two."),
        head("Sub", 3), para("Three."),
    ]
    paths = [c.heading_path for c in chunk_document(doc(items), SMALL)]
    assert paths == [["Title", "Part 1"], ["Title", "Part 2"], ["Title", "Part 2", "Sub"]]


def test_no_chunk_is_over_the_cap():
    items = [head("A")] + [para(sentences(30, f"P{i}")) for i in range(4)]
    chunks = chunk_document(doc(items), SMALL)
    assert len(chunks) > 4
    assert all(tokens(c) <= SMALL.chunk_cap_tokens for c in chunks)


def test_long_paragraph_splits_only_at_sentence_ends_and_loses_nothing():
    text = sentences(30)
    chunks = chunk_document(doc([para(text)]), SMALL)
    assert len(chunks) > 1
    assert all(c.text.endswith("short.") and c.text.startswith("Sentence") for c in chunks)
    found = set()
    for c in chunks:
        found.update(split_sentences(c.text))
    assert found == set(split_sentences(text))


def test_overlap_is_whole_sentences_from_the_previous_chunk_within_the_limit():
    chunks = chunk_document(doc([para(sentences(30))]), SMALL)
    prev, nxt = split_sentences(chunks[0].text), split_sentences(chunks[1].text)
    shared = [s for s in nxt if s in prev]
    assert shared, "the second chunk should start with sentences from the first"
    assert nxt[: len(shared)] == shared and prev[-len(shared):] == shared
    assert sum(estimate_tokens(s, SMALL) for s in shared) <= SMALL.chunk_overlap_tokens


def test_no_overlap_when_set_to_zero():
    s = Settings(chunk_target_tokens=50, chunk_cap_tokens=60, chunk_overlap_tokens=0)
    chunks = chunk_document(doc([para(sentences(30))]), s)
    assert set(split_sentences(chunks[0].text)).isdisjoint(split_sentences(chunks[1].text))


def test_page_range_ignores_overlap_text_from_the_previous_page():
    items = [para(sentences(5, "First"), page=1), para(sentences(5, "Second"), page=2)]
    chunks = chunk_document(doc(items), SMALL)
    assert len(chunks) == 2
    assert "First" in chunks[1].text  # overlap came from page 1
    assert (chunks[1].page_start, chunks[1].page_end) == (2, 2)


def test_without_headings_the_document_is_packed_as_one_section():
    chunks = chunk_document(doc([para(sentences(30)), para(sentences(30, "More"))]), SMALL)
    assert len(chunks) > 2 and all(c.heading_path == [] for c in chunks)
    assert all(c.context == "Test Doc | test" for c in chunks)


def test_one_huge_sentence_is_split_at_words_under_the_cap():
    huge = " ".join(f"w{i}" for i in range(400)) + "."
    chunks = chunk_document(doc([para(huge)]), SMALL)
    assert len(chunks) > 1 and all(tokens(c) <= SMALL.chunk_cap_tokens for c in chunks)


def test_overlap_is_dropped_when_it_would_push_a_chunk_over_the_cap():
    s = Settings(chunk_target_tokens=50, chunk_cap_tokens=55, chunk_overlap_tokens=20)
    big = "This sentence is long enough to fill most of a chunk by itself, so it goes alone here today."
    chunks = chunk_document(doc([para(sentences(5)), para(big + " " + big)]), s)
    assert all(tokens(c, s) <= s.chunk_cap_tokens for c in chunks)


def test_chunk_ids_and_indexes_run_in_document_order():
    items = [head("A"), para("Alpha."), table([["h1", "h2"], ["a", "b"]]), head("B"), para("Beta.")]
    chunks = chunk_document(doc(items), SMALL)
    assert [c.chunk_index for c in chunks] == [0, 1, 2]
    assert [c.id for c in chunks] == ["test.pdf#0", "test.pdf#1", "test.pdf#2"]


def test_ingestion_date_is_stored_on_every_chunk():
    chunks = chunk_document(doc([para("One."), head("B"), para("Two.")]), SMALL, ingested_at="2026-12-19")
    assert {c.ingested_at for c in chunks} == {"2026-12-19"}


def test_chunks_from_ocr_pages_are_flagged():
    chunks = chunk_document(doc([para("Scanned text.", page=2), para("Clean.", page=1)], ocr_pages={2}), SMALL)
    assert chunks[0].ocr is True
    chunks = chunk_document(doc([para("Clean.", page=1)], ocr_pages={2}), SMALL)
    assert chunks[0].ocr is False


# ---------------------------------------------------------------------- tables


ROWS = [["Level", "Bar size", "Spacing"], ["Level 2", "#5", "14"], ["Level 3", "#5", "12"]]


def test_a_table_fitting_the_cap_is_one_chunk_of_its_own():
    items = [head("A"), para("Intro text."), table(ROWS), para("After text.")]
    chunks = chunk_document(doc(items), SMALL)
    assert [c.kind for c in chunks] == ["text", "table", "text"]
    assert chunks[1].text == "Level | Bar size | Spacing\nLevel 2 | #5 | 14\nLevel 3 | #5 | 12"


def test_caption_after_the_table_stays_with_it():
    items = [head("A"), table(ROWS), para("Table 3-A: Slab bars."), para("Other text.")]
    chunks = chunk_document(doc(items), SMALL)
    assert [c.kind for c in chunks] == ["table", "text"]
    assert chunks[0].text.startswith("Table 3-A: Slab bars.\nLevel | Bar size")
    assert "Table 3-A" not in chunks[1].text


def test_caption_before_the_table_stays_with_it():
    items = [head("A"), para("Other text."), para("Table 2: Deductibles."), table(ROWS)]
    chunks = chunk_document(doc(items), SMALL)
    assert [c.kind for c in chunks] == ["text", "table"]
    assert chunks[1].text.startswith("Table 2: Deductibles.\n")


def test_a_long_paragraph_that_mentions_a_table_is_not_taken_as_a_caption():
    long_text = "Table 3-A lists the values. " + sentences(10)
    chunks = chunk_document(doc([head("A"), para(long_text), table(ROWS)]), SMALL)
    assert chunks[0].kind == "text" and "Table 3-A lists" in chunks[0].text


def test_long_table_splits_into_row_groups_that_each_repeat_the_header():
    rows = [["Code", "Value"]] + [[f"ROW-{i:03d}", f"value number {i}"] for i in range(40)]
    chunks = chunk_document(doc([table(rows)]), SMALL)
    assert len(chunks) > 1 and all(c.kind == "table" for c in chunks)
    for c in chunks:
        assert c.text.splitlines()[0] == "Code | Value"
        assert tokens(c) <= SMALL.chunk_cap_tokens
    body = [line for c in chunks for line in c.text.splitlines()[1:]]
    assert body == [f"ROW-{i:03d} | value number {i}" for i in range(40)]


def test_a_row_is_never_split_from_its_cells():
    groups = table_groups([["A", "B"]] + [[f"a{i}", f"b{i}"] for i in range(30)], SMALL)
    assert all(len(row) == 2 for g in groups for row in g)


# --------------------------------------------------------------------- context


def test_context_prefix_has_title_then_path_without_repeating_the_title():
    assert context_prefix("Form HO-3", ["Form HO-3", "Section I", "4. Water"]) == "Form HO-3 > Section I > 4. Water"
    assert context_prefix("Form HO-3", []) == "Form HO-3"


def test_embed_text_puts_the_context_before_the_text():
    c = chunk_document(doc([head("Part 1"), para("Clause text.")]), SMALL)[0]
    assert c.embed_text == "Test Doc > Part 1 | test\nClause text."


def test_settings_change_the_chunk_size():
    text = sentences(60)
    small = chunk_document(doc([para(text)]), Settings(chunk_target_tokens=100, chunk_cap_tokens=120, chunk_overlap_tokens=10))
    large = chunk_document(doc([para(text)]), Settings(chunk_target_tokens=300, chunk_cap_tokens=360, chunk_overlap_tokens=10))
    assert len(small) > len(large)


# ---------------------------------------------------------------- D29: tiny chunks join a neighbour in the section
def make_chunk(i, text, path=("Part",), page=1, kind="text"):
    from app.chunking import Chunk
    return Chunk("t.pdf", i, text, "Test Doc > " + " > ".join(path), page, page, list(path), kind, False, "2026-01-01")


def test_a_tiny_chunk_is_merged_into_the_previous_chunk_of_its_section():
    from app.chunking import merge_small_chunks
    big = sentences(8)
    out = merge_small_chunks([make_chunk(0, big), make_chunk(1, "b."), make_chunk(2, big, ("Other",))], SMALL_MIN)
    assert [c.text for c in out] == [big + "\nb.", big]
    assert [c.chunk_index for c in out] == [0, 1]


def test_a_tiny_first_chunk_joins_the_next_chunk_and_widens_the_page_range():
    from app.chunking import merge_small_chunks
    big = sentences(8)
    out = merge_small_chunks([make_chunk(0, "12.", page=1), make_chunk(1, big, page=2)], SMALL_MIN)
    assert len(out) == 1 and out[0].text == "12.\n" + big
    assert (out[0].page_start, out[0].page_end) == (1, 2)


def test_a_tiny_chunk_alone_in_its_section_is_kept():
    from app.chunking import merge_small_chunks
    big = sentences(8)
    chunks = [make_chunk(0, "07/25", ("Cover",)), make_chunk(1, big, ("Contents",))]
    assert [c.text for c in merge_small_chunks(chunks, SMALL_MIN)] == ["07/25", big]


def test_a_tiny_chunk_never_merges_into_a_table():
    from app.chunking import merge_small_chunks
    chunks = [make_chunk(0, "Note.", ("Part",)), make_chunk(1, "A | B\n1 | 2", ("Part",), kind="table")]
    assert [c.kind for c in merge_small_chunks(chunks, SMALL_MIN)] == ["text", "table"]


SMALL_MIN = Settings(chunk_target_tokens=50, chunk_cap_tokens=60, chunk_overlap_tokens=12, chunk_min_tokens=10)


def test_document_info_has_the_file_name_words_and_the_version_from_page_one():
    items = [Item("paragraph", 1, "Acme Mutual, Edition 01/2023. This form..."),
             Item("paragraph", 2, "Effective 3/1/2019 for older claims.")]
    doc = Document("HO3_form-v2.pdf", "Form", [], items)
    assert document_info(doc) == "HO3 form v2 | Edition 01/2023"


def test_document_info_ignores_dates_that_are_not_on_page_one_or_not_a_version():
    items = [Item("paragraph", 1, "The meeting was on 03/05/2026."), Item("paragraph", 2, "Rev. 2024-03-01")]
    assert document_info(Document("minutes.pdf", "Minutes", [], items)) == "minutes"
