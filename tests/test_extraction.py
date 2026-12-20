import json
from pathlib import Path

import pymupdf
import pytest

from app.chunking import chunk_document
from app.extraction import outline_entries
from app.extraction import ExtractionError, extract_pdf, join_lines, label_lines, starts_new_paragraph, Line
from app.settings import Settings

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "eval" / "corpus"
SETTINGS = Settings()


def make_pdf(pages):
    """pages: a list of pages; a page is a list of (text, size, bold, y). Adds a footer to each page."""
    pdf = pymupdf.open()
    for n, lines in enumerate(pages, start=1):
        page = pdf.new_page()
        for text, size, bold, y in lines:
            page.insert_text((72, y), text, fontsize=size, fontname="hebo" if bold else "helv")
        page.insert_text((72, 825), f"Test Doc | page {n}", fontsize=8, fontname="helv")
    data = pdf.tobytes()
    pdf.close()
    return data


def body(lines_text, y0=150, size=10):
    return [(t, size, False, y0 + i * 14) for i, t in enumerate(lines_text)]


# ---------------------------------------------------------------- small helpers


def test_join_lines_removes_a_line_end_hyphen_from_a_word():
    assert join_lines("the install-", "ation guide") == "the installation guide"


def test_join_lines_keeps_hyphens_next_to_digits():
    assert join_lines("see part A-", "12 for more") == "see part A- 12 for more"
    assert join_lines("code 30-", "40 applies") == "code 30- 40 applies"
    assert join_lines("part-", "B applies") == "part- B applies"


def test_join_lines_normal_lines_get_a_space():
    assert join_lines("one", "two") == "one two"


def test_paragraph_break_depends_on_the_vertical_gap():
    a, b, c = Line("a", 10, False, 100, 1), Line("b", 10, False, 114, 1), Line("c", 10, False, 140, 1)
    assert not starts_new_paragraph(a, b, SETTINGS)
    assert starts_new_paragraph(b, c, SETTINGS)
    assert starts_new_paragraph(c, a, SETTINGS)  # moving up the page means a new column or block


# ------------------------------------------------------------ generated PDFs


def test_headings_levels_and_paragraphs():
    page = [("Big Title", 18, True, 80), ("Part One", 13, True, 120)]
    page += body(["First line of clause one", "continues here.", ], 150)
    page += body(["Clause two starts after a gap."], 190)
    doc = extract_pdf(make_pdf([page, body(["More on page two."], 100)]), "t.pdf", SETTINGS)
    kinds = [(i.kind, i.level, i.text) for i in doc.items]
    assert kinds[:4] == [
        ("heading", 1, "Big Title"),
        ("heading", 2, "Part One"),
        ("paragraph", 0, "First line of clause one continues here."),
        ("paragraph", 0, "Clause two starts after a gap."),
    ]
    assert doc.title == "Big Title"


def test_repeating_footers_are_removed_but_body_text_is_kept():
    pages = [body([f"Real content for page {n}."], 100) for n in (1, 2, 3)]
    doc = extract_pdf(make_pdf(pages), "t.pdf", SETTINGS)
    texts = [i.text for i in doc.items]
    assert texts == [f"Real content for page {n}." for n in (1, 2, 3)]


def test_a_one_page_file_keeps_its_footer_because_nothing_repeats():
    text = ["This single page has enough ordinary body text that it stays the most common font size."]
    doc = extract_pdf(make_pdf([body(text, 100)]), "t.pdf", SETTINGS)
    assert any("Test Doc" in i.text for i in doc.items)


def test_paragraph_continues_across_a_page_break():
    p1 = body(["The contractor shall submit the drawings before the"], 680)
    p2 = body(["work begins. Then the review starts."], 80)
    doc = extract_pdf(make_pdf([p1, p2]), "t.pdf", SETTINGS)
    assert len(doc.items) == 1
    item = doc.items[0]
    assert (item.page, item.page_end) == (1, 2)
    assert item.text == "The contractor shall submit the drawings before the work begins. Then the review starts."


def test_paragraph_ending_with_a_period_is_not_joined_to_the_next_page():
    doc = extract_pdf(make_pdf([body(["Ends here."], 680), body(["starts lowercase."], 80)]), "t.pdf", SETTINGS)
    assert len(doc.items) == 2


def test_a_page_with_no_text_needs_ocr_and_the_others_do_not():
    pages = [body(["Plenty of text on this page for sure."], 100), [], body(["Text again on page three."], 100)]
    doc = extract_pdf(make_pdf(pages), "t.pdf", SETTINGS)
    assert [p.needs_ocr for p in doc.pages] == [False, True, False]
    assert [p.ocr for p in doc.pages] == [False, False, False]


def test_title_falls_back_to_the_file_name():
    doc = extract_pdf(make_pdf([body(["Just ordinary body text that is long enough to set the body size."], 100)]), "my_policy_form.pdf", SETTINGS)
    assert doc.title == "my policy form"


def test_bytes_and_paths_give_the_same_result(tmp_path):
    data = make_pdf([body(["Same text either way."], 100)])
    f = tmp_path / "x.pdf"
    f.write_bytes(data)
    assert [i.text for i in extract_pdf(f, "x.pdf", SETTINGS).items] == [i.text for i in extract_pdf(data, "x.pdf", SETTINGS).items]


def test_a_file_that_is_not_a_pdf_raises_a_clear_error():
    with pytest.raises(ExtractionError):
        extract_pdf(b"this is not a pdf", "bad.pdf", SETTINGS)


# ------------------------------------------------------ the synthetic corpora


def corpus_files():
    return sorted(p for p in CORPUS.glob("*/*.pdf") if not p.parent.name.endswith("_v2"))


def test_the_corpus_is_present():
    manifest = json.loads((CORPUS / "MANIFEST.json").read_text())
    assert len(corpus_files()) == sum(len(files) for files in manifest.values()) > 0


@pytest.mark.parametrize("path", corpus_files(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_every_corpus_file_chunks_within_the_rules(path):
    doc = extract_pdf(path, path.name, SETTINGS)
    chunks = chunk_document(doc, SETTINGS)
    assert chunks, "every file has some text"
    for c in chunks:
        assert 1 <= c.page_start <= c.page_end <= len(doc.pages)
        assert c.text.strip() and c.context.startswith(doc.title)
        assert len(c.text) / SETTINGS.chars_per_token <= SETTINGS.chunk_cap_tokens + 1


def test_pages_without_text_match_the_manifest_scanned_pages():
    manifest = json.loads((CORPUS / "MANIFEST.json").read_text())
    for scenario, files in manifest.items():
        for name, info in files.items():
            doc = extract_pdf(CORPUS / scenario / name, name, SETTINGS)
            assert len(doc.pages) == info["pages"], name
            assert [p.number for p in doc.pages if p.needs_ocr] == info["scanned_pages"], name


def test_the_slab_table_is_one_chunk_with_its_header_and_caption():
    path = CORPUS / "construction" / "03_30_00_cast_in_place_concrete.pdf"
    chunks = chunk_document(extract_pdf(path, path.name, SETTINGS), SETTINGS)
    tables = [c for c in chunks if c.kind == "table"]
    assert len(tables) == 1 and tables[0].page_start == 3
    lines = tables[0].text.splitlines()
    assert lines[0].startswith("Table 3-A")
    assert lines[1] == "Level | Bar size | Spacing (inches on center) | Clear cover (inches)"
    assert "Level 3 | #5 | 12 | 1.5" in lines


def test_footers_do_not_leak_into_corpus_chunks():
    path = CORPUS / "construction" / "site_safety_manual.pdf"
    chunks = chunk_document(extract_pdf(path, path.name, SETTINGS), SETTINGS)
    assert not any("Synthetic test document" in c.text for c in chunks)


def test_a_code_with_a_hyphen_and_digits_survives_extraction():
    path = CORPUS / "construction" / "rfi_log.pdf"
    text = " ".join(c.text for c in chunk_document(extract_pdf(path, path.name, SETTINGS), SETTINGS))
    assert "RFI-019" in text and "S-102" in text


# ---------------------------------------------------------------- D31: a complete sentence is not a heading
def test_a_wrapped_large_bold_sentence_is_body_text_and_a_short_line_is_a_heading():
    from app.extraction import Line, heading_level
    body = 9.0
    from app.extraction import mark_sentences
    wrapped = [Line("You must send us a signed proof of", 13.0, True, 100.0, 1),
               Line("loss within 60 days after we ask for it.", 13.0, True, 116.0, 1)]
    head = [Line("Duties after loss", 13.0, True, 140.0, 1)]
    mark_sentences(wrapped + head, SETTINGS)
    assert [heading_level(l, body, [13.0], SETTINGS) for l in wrapped] == [0, 0]
    assert heading_level(head[0], body, [13.0], SETTINGS) == 1


# ---------------------------------------------------------------- D30: body size per page
def test_body_text_on_a_page_of_larger_type_is_not_read_as_headings():
    """Three pages in 8 pt make 8 pt the body size of the file; page 1 is set in 10.5 pt and its paragraph does
    not end in a full stop, so only the per-page body size keeps it from being a heading."""
    big = body(["The employer shall keep each of the following records for the life of the", 
                "project and shall make them available to the inspector on request, together with",
                "the inspection tags removed from each unit, as follows"], 100, 10.5)
    small = lambda n: body([f"Entry {n}.{i} of the appendix lists a class of ladder and the work it may be used for" for i in range(30)], 80, 8)
    doc = extract_pdf(make_pdf([big, small(2), small(3), small(4)]), "t.pdf", SETTINGS)
    first = [i for i in doc.items if i.page == 1]
    assert [i.kind for i in first] == ["paragraph"]
    assert first[0].text.endswith("as follows")


def test_a_short_cover_page_uses_the_body_size_of_the_file():
    cover = [("Safety Standard", 30, True, 200)]
    doc = extract_pdf(make_pdf([cover, body(["Body text of the second page goes here and is long enough."] * 6, 100)]), "t.pdf", SETTINGS)
    assert doc.items[0].kind == "heading" and doc.items[0].text == "Safety Standard"


# ---------------------------------------------------------------- D28: decoration lines
def test_a_row_of_asterisks_is_dropped_and_not_made_a_heading():
    page = [("*" * 60, 9, True, 100), ("NOTE: Edit this section to suit the project and delete the note.", 9, True, 114),
            ("*" * 60, 9, True, 128)] + body(["Real text of the clause follows here and is long enough to count."] * 3, 160, 9)
    doc = extract_pdf(make_pdf([page, body(["Second page text."], 100, 9)]), "t.pdf", SETTINGS)
    assert not any("*" in i.text for i in doc.items)
    assert any("NOTE: Edit this section" in i.text for i in doc.items)


# ---------------------------------------------------------------- D32: footers that alternate by page
def alternating_pdf(n_pages, cover=True, even_text="Forms Library", odd_text="Commentary on the Form"):
    pdf = pymupdf.open()
    for n in range(1, n_pages + 1):
        page = pdf.new_page()
        if cover and n == 1:
            continue  # a cover with no text
        for i in range(6):
            page.insert_text((72, 120 + i * 14), f"Body line {i} of page {n} with enough words to count as text.", fontsize=10)
        page.insert_text((72, 825), even_text if n % 2 == 0 else odd_text, fontsize=8)
    data = pdf.tobytes()
    pdf.close()
    return data


def test_footers_that_alternate_between_even_and_odd_pages_are_removed():
    doc = extract_pdf(alternating_pdf(6), "t.pdf", SETTINGS)
    text = " ".join(i.text for i in doc.items)
    assert "Forms Library" not in text and "Commentary on the Form" not in text
    assert "Body line 0 of page 2" in text


def test_a_margin_line_on_only_a_few_pages_is_kept():
    pdf = pymupdf.open()
    for n in range(1, 7):
        page = pdf.new_page()
        for i in range(6):
            page.insert_text((72, 120 + i * 14), f"Body line {i} of page {n} with enough words to count as text.", fontsize=10)
        if n in (2, 3):
            page.insert_text((72, 825), "Continued on the next sheet", fontsize=8)
    doc = extract_pdf(pdf.tobytes(), "t.pdf", SETTINGS)
    assert "Continued on the next sheet" in " ".join(i.text for i in doc.items)


# ---------------------------------------------------------------- D27: columns of running text
def columns_pdf(rows):
    """rows: a list of rows, each a list of (x, text). Each cell is drawn as its own string, row by row."""
    pdf = pymupdf.open()
    page = pdf.new_page()
    for r, cells in enumerate(rows):
        for x, text in cells:
            page.insert_text((x, 100 + r * 12), text, fontsize=9, fontname="helv")
    page.insert_text((72, 825), "Footer text", fontsize=8)
    data = pdf.tobytes()
    pdf.close()
    return data


def test_two_columns_written_row_by_row_are_read_down_each_column():
    left = [f"left column line {i} has several plain words in it" for i in range(14)]
    right = [f"right column line {i} has several plain words in it" for i in range(14)]
    rows = [[(72, l), (320, r)] for l, r in zip(left, right)]
    doc = extract_pdf(columns_pdf(rows), "t.pdf", SETTINGS)
    text = " ".join(i.text for i in doc.items)
    assert text.index("left column line 13") < text.index("right column line 0")
    assert "left column line 3 has several plain words in it left column line 4" in text


def test_a_borderless_table_of_short_cells_is_read_across_each_row():
    rows = [[(72, "Kestrel"), (150, "Kestrel Labor Safety Office"), (420, "(555) 010-0142")],
            [(72, "Marlow"), (150, "Marlow Workplace Standards"), (420, "(555) 010-0177")]] * 4
    doc = extract_pdf(columns_pdf(rows), "t.pdf", SETTINGS)
    text = " ".join(i.text for i in doc.items)
    assert "Kestrel Kestrel Labor Safety Office (555) 010-0142" in text


def test_a_label_column_beside_running_text_is_not_a_column():
    rows = [[(72, f"{chr(97 + i)}."), (110, f"item {i} of the list is a sentence with enough words in it")] for i in range(10)]
    doc = extract_pdf(columns_pdf(rows), "t.pdf", SETTINGS)
    text = " ".join(i.text for i in doc.items)
    assert "a. item 0 of the list" in text


def test_a_full_width_line_splits_the_page_into_stretches():
    cells = lambda i: [(72, f"upper left {i} has several plain words in it"), (320, f"upper right {i} has several plain words in it")]
    rows = [cells(i) for i in range(6)] + [[(72, "A full width line that crosses both columns of the page entirely here")]]
    rows += [[(72, f"lower left {i} has several plain words in it"), (320, f"lower right {i} has several plain words in it")] for i in range(6)]
    text = " ".join(i.text for i in extract_pdf(columns_pdf(rows), "t.pdf", SETTINGS).items)
    assert text.index("upper right 5") < text.index("A full width line") < text.index("lower left 0")


# ------------------------------------------------------------ running lines of one section (D43)


def sectioned_pdf():
    """Ten pages. Pages 2 to 5 are one section: a large title on its first page, a small running footer after it."""
    pages = []
    for n in range(1, 11):
        lines = body([f"Body text of page {n} says something different here."], 300)
        if n == 2:
            lines.append(("Scaffold Requirements", 14, True, 40))
        if n in (3, 4, 5):
            lines.append(("Scaffold Requirements", 9, False, 800))
        if n in (8, 9):
            lines.append(("Only Two Pages", 9, False, 800))
        pages.append(lines)
    return make_pdf(pages)


def test_a_footer_that_runs_through_one_section_is_removed_and_its_title_stays():
    doc = extract_pdf(sectioned_pdf(), "s.pdf", SETTINGS)
    hits = [(i.page, i.kind) for i in doc.items if "Scaffold Requirements" in i.text]
    assert hits == [(2, "heading")]


def test_a_line_on_only_two_pages_is_kept_and_the_rule_can_be_turned_off():
    doc = extract_pdf(sectioned_pdf(), "s.pdf", SETTINGS)
    assert any("Only Two Pages" in i.text for i in doc.items)
    off = extract_pdf(sectioned_pdf(), "s.pdf", Settings(section_repeat_min_pages=0))
    assert sum("Scaffold Requirements" in i.text for i in off.items) > 1


# ------------------------------------------------------- numbers drawn as pictures (D48)


def number_image(text):
    source = pymupdf.open()
    page = source.new_page(width=4 + 6 * len(text), height=12)
    page.insert_text((2, 9.5), text, fontsize=9, fontname="hebo")
    return page.get_pixmap(dpi=600).tobytes("png")


def numbered_pdf(numbers):
    """A title, a picture of a number and a clause beside it, for each number. None draws no title."""
    pdf = pymupdf.open()
    page = pdf.new_page()
    for i, (number, title) in enumerate(numbers):
        y = 100 + i * 80
        if title:
            page.insert_text((72, y), title, fontsize=10, fontname="hebo")
        page.insert_image(pymupdf.Rect(72, y + 14, 80, y + 24), stream=number_image(number))
        page.insert_text((110, y + 22), f"(1) The rule about topic {i} applies to every owner.", fontsize=10)
    return pdf.tobytes()


def headings(data):
    return [i.text for i in extract_pdf(data, "n.pdf", SETTINGS).items if i.kind == "heading"]


def test_picture_numbers_join_their_titles_or_stand_alone():
    pytest.importorskip("pytesseract")
    data = numbered_pdf([("1", "Fees"), ("2", "Repairs"), ("3", None), ("4", "Pets")])
    assert headings(data) == ["1 Fees", "2 Repairs", "3", "4 Pets"]


def test_too_few_picture_numbers_are_ignored():
    assert headings(numbered_pdf([("1", "Fees"), ("2", "Repairs")])) == ["Fees", "Repairs"]


def test_labels_skip_misreads_and_fill_a_single_gap():
    lines = [Line(str(i), 10, False, i, 1) for i in range(6)]
    label_lines(list(zip(lines, ["1", "2", "", "4", "71", "6"])), SETTINGS)
    assert [l.label for l in lines] == ["1", "2", "3", "4", "5", "6"]


def test_numbers_that_share_a_stored_image_are_still_told_apart():
    """Word draws each number as one block of colour with the digit's shape in a mask."""
    pytest.importorskip("pytesseract")
    pdf = pymupdf.open()
    page = pdf.new_page()
    black = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 66, 100), False)
    black.clear_with(0)
    for i, number in enumerate("1236"):
        shape = pymupdf.Pixmap(number_image(number))
        shape = pymupdf.Pixmap(pymupdf.csGRAY, shape)
        shape.invert_irect(shape.irect)
        y = 100 + i * 80
        page.insert_image(pymupdf.Rect(72, y, 80, y + 10), stream=black.tobytes("png"), mask=shape.tobytes("png"))
        page.insert_text((110, y + 8), f"(1) The rule about topic {i} applies to every owner.", fontsize=10)
    assert headings(pdf.tobytes()) == ["1", "2", "3", "6"]


def test_a_cover_list_in_large_type_does_not_become_a_parent_heading():
    cover = [("Plan Rules", 18, True, 80)]
    cover += [(t, 14, False, 130 + i * 30) for i, t in enumerate(["Amendments:", "Filed in July", "AB1234567"])]
    later = [("Parking", 10, True, 100)] + body(["Residents park in their own stall only and nowhere else."] * 4, y0=130)
    doc = extract_pdf(make_pdf([cover, later]), "c.pdf", SETTINGS)
    paths = [c.heading_path for c in chunk_document(doc, SETTINGS)]
    assert not any("AB1234567" in p for path in paths for p in path)
    assert any(path and path[-1] == "Parking" for path in paths)
    assert any("AB1234567" in c.text for c in chunk_document(doc, SETTINGS))  # the text is kept


def test_several_bold_body_size_titles_in_a_row_stay_headings():
    page = [("Part One", 10, True, 90), ("Duties of owners", 10, True, 130), ("Payment of fees", 10, True, 170)]
    doc = extract_pdf(make_pdf([page + body(["An owner pays the fee on the first day of each month."] * 4, y0=210)]),
                      "t.pdf", SETTINGS)
    assert [i.text for i in doc.items if i.kind == "heading"] == ["Part One", "Duties of owners", "Payment of fees"]


# ------------------------------------------------------- tables ruled only with horizontal lines (D50)


def ruled_pdf(blocks):
    """blocks: lists of rows; each row is a list of (x, text). Every row has a line above and below it."""
    pdf = pymupdf.open()
    page = pdf.new_page()
    y = 100
    for rows in blocks:
        page.draw_line((60, y), (540, y))
        for row in rows:
            for x, text in row:
                page.insert_text((x, y + 20), text, fontsize=10)
            y += 32
            page.draw_line((60, y), (540, y))
            page.draw_line((60, y), (540, y))  # LaTeX and others draw each rule twice
        y += 40
    return pdf.tobytes()


def test_a_table_with_horizontal_lines_only_is_read_by_rows():
    cover = [[(70, "Coverages"), (380, "Limit"), (470, "Premium")], [(70, "Contents cover"), (380, "$75,000"), (470, "$38.14")]]
    excess = [[(70, "Deductibles"), (380, "Amount")], [(70, "Standard"), (380, "$2,500")], [(70, "Earthquake"), (380, "$5,000")]]
    doc = extract_pdf(ruled_pdf([cover, excess]), "d.pdf", SETTINGS)
    chunks = chunk_document(doc, SETTINGS)
    assert [c.kind for c in chunks] == ["table", "table"]
    assert chunks[0].text == "Coverages | Limit | Premium\nContents cover | $75,000 | $38.14"
    assert chunks[1].text == "Deductibles | Amount\nStandard | $2,500\nEarthquake | $5,000"
    assert chunks[1].heading_path[-1] == "Deductibles"


def test_lines_used_to_divide_sections_of_prose_do_not_make_a_table():
    prose = [[(70, "The owner must keep the unit in good repair at all times and report damage.")]] * 3
    doc = extract_pdf(ruled_pdf([prose]), "p.pdf", SETTINGS)
    assert all(i.kind != "table" for i in doc.items)


def outlined_pdf(toc):
    """Two specification sections. A large stray line in the first must not become the parent of the second."""
    doc = pymupdf.open()
    for number, name in [("033000", "CONCRETE WORK"), ("055000", "METAL RAILINGS")]:
        page = doc.new_page()
        page.insert_text((72, 150), f"SECTION {number}", fontsize=10, fontname="hebo")
        page.insert_text((72, 170), name, fontsize=10, fontname="hebo")
        if number == "033000":
            page.insert_text((72, 300), "Stray Banner Line", fontsize=18)
        for i in range(6):
            page.insert_text((72, 340 + i * 14), f"Body text about {name.lower()} requirements line {i}", fontsize=10)
    if toc:
        doc.set_toc(toc)
    return doc.tobytes()


def paths(data, **settings):
    s = Settings(**settings)
    return [c.heading_path for c in chunk_document(extract_pdf(data, "spec.pdf", s), s)]


TOC = [[1, "03 30 00 - Concrete Work", 1], [1, "05 50 00 - Metal Railings", 2], [1, "Railings", 2]]


def test_outline_entries_become_the_top_headings():
    last = paths(outlined_pdf(TOC))[-1]
    assert "05 50 00 - Metal Railings" in last or "Railings" in last
    assert "Stray Banner Line" not in last


def test_a_short_or_unordered_outline_is_ignored():
    s = Settings()
    assert outline_entries([[1, "Only", 1]], 5, s) == []
    assert outline_entries([[1, "b", 3], [1, "a", 1], [1, "c", 4]], 5, s) == []  # too few left in order
    stray = [[1, "a", 1], [1, "see appendix", 5], [1, "b", 2], [1, "c", 3]]
    assert [t for _, _, t in outline_entries(stray, 5, s)] == ["a", "b", "c"]
    assert outline_entries([[2, "a", 1], [3, "b", 2], [2, "c", 2]], 5, s) == [(1, 1, "a"), (2, 2, "b"), (1, 2, "c")]


def test_an_outline_whose_titles_are_not_on_their_pages_is_ignored():
    wrong = [[1, "Quarterly Revenue Summary", 1], [1, "Employee Holiday Calendar", 2], [1, "Parking Allocation", 2]]
    assert not any("Parking Allocation" in path for path in paths(outlined_pdf(wrong)))
    assert any("Parking Allocation" in path for path in paths(outlined_pdf(wrong), outline_min_match=0))
