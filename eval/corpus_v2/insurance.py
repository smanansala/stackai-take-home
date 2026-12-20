"""Insurance v2: a two-column policy form in two editions, a commentary and a consumer handout. All invented."""
import io

from PIL import Image, ImageDraw
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Paragraph, Table, TableStyle

from .common import H, MARGIN, W, Doc, columns, one_column, scan_image, style

PROJECT = "Prairie Mutual Insurance Company"
F23 = "dwelling_form_2023_edition.pdf"
F25 = "dwelling_form_2025_edition.pdf"
CM = "form_commentary_2025_edition.pdf"
HD = "consumer_coverage_guide.pdf"
SCANNED = {}
PAGES = {}  # (file, key) -> pdf page of a planted fact, filled while building


def note(d, file, key):
    PAGES[(file, key)] = d.page


# ===================================================================== policy form, two editions
EDITIONS = {
    F23: dict(code="01/2023", proof="90 days", ded="$1,000", ded_sentence="Our deductible is $1,000 for each loss.",
              notice="as soon as reasonably possible", vacant="60 consecutive days", other="10 percent",
              repairs="$2,000"),
    F25: dict(code="01/2025", proof="60 days", ded="$2,500", ded_sentence="Our deductible is $2,500 for wind and hail "
              "losses and $1,000 for every other loss.", notice="within 14 days", vacant="45 consecutive days",
              other="15 percent", repairs="$3,000"),
}


def filler(n, topic):
    """Distinct policy-style clauses with numbers that do not collide with the planted facts."""
    verbs = ["repair", "replace", "rebuild", "restore", "inspect", "secure"]
    out = []
    for i in range(n * 4):
        k = 3 + (i * 7 + len(topic)) % 11
        out.append(f"{i + 1}. We will {verbs[(i + len(topic)) % 6]} covered property described under "
                   f"{topic} when the loss is reported and the damage is not excluded below. Payment for item "
                   f"{k} of the schedule is limited to the amount shown and is reduced by any prior payment on "
                   f"the same item.")
    return out


def form(path, file):
    E = EDITIONS[file]

    def two_pass(total):
        def layout(doc, n):
            doc.c.setFont("Times-Roman", 7.5)
            if n >= 3 and getattr(doc, "mode", "") != "stop":
                doc.c.drawString(MARGIN, 40, f"Form DF-100 Edition {E['code']}")
                doc.c.drawRightString(W - MARGIN, 40, f"PAGE {n - 2} OF {total}")
                doc.footer_notice(y=26)
            if getattr(doc, "mode", "") == "large":
                return one_column(top=H - 70, bottom=60)
            return columns(2, top=H - 56, bottom=60, gutter=20)
        return layout

    def build(total):
        d = Doc(path, two_pass(total), PROJECT)
        d.mode = ""
        # cover: shapes only
        d.blank_page()
        d.c.setFillColor(colors.HexColor("#2d5a3d"))
        d.c.rect(0, 0, W, H, stroke=0, fill=1)
        d.c.setFillColor(colors.HexColor("#e8e0c8"))
        d.c.circle(W / 2, H / 2, 120, stroke=0, fill=1)
        d.c.setFillColor(colors.black)
        d.blank_page()  # printed blank
        b = style("b", "Times-Roman", 8.6, 10.4, alignment=TA_JUSTIFY)
        hd = style("hd", "Helvetica-Bold", 9.5, 12, spaceBefore=6, spaceAfter=2)
        key = style("key", "Helvetica-Bold", 13, 16, spaceBefore=4, spaceAfter=4)
        d.mode = "large"
        d.new_page()
        big = style("big", "Helvetica", 15, 20, spaceAfter=8)
        d.para("<b>Important notice to policyholders</b>", style("bt", "Helvetica-Bold", 19, 24, spaceAfter=10), 6)
        d.para(f"If your home is damaged and is not safe to live in, you may make reasonable emergency repairs "
               f"to protect it from more damage. We will repay reasonable emergency repair costs up to "
               f"{E['repairs']}. Keep every receipt.", big, 6)
        note(d, file, "repairs")
        d.para("Read your whole policy. This notice does not change it.", big, 6)
        d.mode = ""
        d.new_page()
        d.para("DWELLING PROPERTY FORM", style("t", "Helvetica-Bold", 12, 15, spaceAfter=4), 2)
        d.para(f"Edition {E['code']}", b, 6)
        d.para("AGREEMENT", hd, 2)
        d.para("We will provide the insurance described in this policy in return for the premium and your "
               "compliance with all applicable policy provisions.", b, 4)
        d.para("DEFINITIONS", hd, 2)
        defs = [("1. <b>You</b> and <b>your</b> mean the person named in the declarations and the spouse if a "
                 "resident of the same household."),
                ("2. <b>We</b>, <b>us</b> and <b>our</b> mean the company providing this insurance."),
                ("3. <b>Residence premises</b> means the dwelling where you live, shown in the declarations, "
                 "including the grounds and other structures at that location."),
                (f"4. <b>Vacant</b> means that no one has lived in the dwelling for {E['vacant']} and that it "
                 f"holds no furniture or personal property in daily use."),
                ("5. <b>Actual cash value</b> means the cost to replace damaged property less a deduction for "
                 "age and wear.")]
        for t in defs:
            d.para(t, b, 3)
            if "Vacant" in t:
                note(d, file, "vacant")
        d.para("SECTION I: COVERAGES", hd, 2)
        d.para("<b>Coverage A, Dwelling.</b> We cover the dwelling on the residence premises, including "
               "attached structures and materials stored there for repair.", b, 3)
        d.para(f"<b>Coverage B, Other Structures.</b> We cover other structures on the residence premises "
               f"set apart from the dwelling. Our limit is {E['other']} of the limit for Coverage A.", b, 3)
        note(d, file, "other")
        for t in filler(6, "Coverage A"):
            d.para(t, b, 2)
        d.para("SECTION I: PERILS INSURED AGAINST", hd, 2)
        for t in filler(7, "perils insured against"):
            d.para(t, b, 2)
        d.para("SECTION I: EXCLUSIONS", hd, 2)
        for t in filler(8, "exclusions"):
            d.para(t, b, 2)
        d.para("SECTION I: CONDITIONS", hd, 2)
        d.para("<b>Deductible.</b> " + E["ded_sentence"] + " The deductible is subtracted from the amount "
               "we owe after any limit is applied.", b, 3)
        note(d, file, "ded")
        for t in filler(5, "conditions"):
            d.para(t, b, 2)
        d.para(f"<b>Duties after loss.</b> You must give us notice of the loss {E['notice']}. Protect the "
               f"property from more damage, and keep a record of repair costs.", b, 3)
        note(d, file, "notice")
        d.para(f"You must send us a signed proof of loss within {E['proof']} after we ask for it.", key, 4)
        note(d, file, "proof")
        for t in filler(6, "loss settlement"):
            d.para(t, b, 2)
        d.para("SECTION II: LIABILITY", hd, 2)
        for t in filler(9, "liability"):
            d.para(t, b, 2)
        d.para("SECTION II: CONDITIONS", hd, 2)
        for t in filler(7, "liability conditions"):
            d.para(t, b, 2)
        d.para("GENERAL CONDITIONS", hd, 2)
        for t in filler(8, "general conditions"):
            d.para(t, b, 2)
        body_pages = d.page - 2
        d.mode = "stop"
        d.blank_page()
        d.blank_page()
        d.c.setFillColor(colors.HexColor("#2d5a3d"))
        d.c.rect(0, 0, W, H, stroke=0, fill=1)
        d.c.setFillColor(colors.black)
        d.save()
        return body_pages

    n = build(0)
    build(n)
    PAGES[(file, "_body_pages")] = n


# ===================================================================== commentary
def commentary(path):
    def layout(doc, n):
        doc.c.setFont("Helvetica", 8)
        if n > 1:
            if n % 2 == 0:
                doc.c.drawString(MARGIN, 40, "PRAIRIE MUTUAL FORMS LIBRARY")
            else:
                doc.c.drawRightString(W - MARGIN, 40, "COMMENTARY ON THE DWELLING FORM")
            doc.footer_notice(y=26)
        return one_column(top=H - 64, bottom=60)

    d = Doc(path, layout, PROJECT)
    b = style("b", "Helvetica", 10, 13.5)
    q = style("q", "Helvetica-Oblique", 10, 13.5, leftIndent=14, textColor=colors.HexColor("#444444"))
    hd = style("hd", "Helvetica-Bold", 12.5, 16, spaceBefore=8, spaceAfter=3)
    d.blank_page()  # cover with a photograph-like image, no text
    img = Image.new("RGB", (900, 600))
    dr = ImageDraw.Draw(img)
    for y in range(600):
        dr.line((0, y, 900, y), fill=(60 + y // 6, 90 + y // 8, 140 - y // 10))
    dr.polygon([(250, 420), (450, 250), (650, 420)], fill=(150, 90, 70))
    dr.rectangle((300, 420, 600, 540), fill=(190, 160, 120))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    buf.seek(0)
    d.c.drawImage(ImageReader(buf), 0, H / 2 - 100, width=W, height=420)
    d.new_page()
    d.para("Commentary on the Dwelling Property Form, 01/2025 edition", style("t", "Helvetica-Bold", 16, 20, spaceAfter=6), 4)
    d.para("This commentary is for staff and agents. It explains the 01/2025 edition and why it differs from the "
           "01/2023 edition. If this commentary and the form disagree, the form controls.", b, 6)
    d.para("Definitions", hd, 2)
    box = Table([[Paragraph("<b>Vacant.</b> The form treats a dwelling as vacant after 45 consecutive days with "
                            "no one living in it. The earlier edition used 60 days.", b)]], colWidths=[W - 2 * MARGIN])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#e6eefb")),
                             ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#6c8ebf")),
                             ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    d.add(box, 8)
    d.para("Duties after loss", hd, 2)
    d.para("Form text: \"You must give us notice of the loss within 14 days.\"", q, 4)
    d.para("Agents often ask how strict the notice rule is. Staff should note that notice should be given within "
           "30 days in most claim files, and that late notice alone does not end coverage.", b, 4)
    note(d, CM, "notice")
    d.para("Proof of loss", hd, 2)
    d.para("The 01/2025 edition shortens the proof of loss period from 90 days to 60 days. The change was made "
           "because late proofs of loss were the most common cause of delay in paying claims, and shorter "
           "periods let adjusters settle files while evidence is fresh.", b, 4)
    note(d, CM, "why")
    d.para("Deductible", hd, 2)
    d.para("The new edition splits the deductible: a higher amount applies to wind and hail losses. All other "
           "losses keep the lower amount. Agents should explain the split at the time of sale.", b, 4)
    d.para("Other structures", hd, 2)
    d.para("The limit for other structures rises from 10 percent to 15 percent of the dwelling limit.", b, 4)
    for i in range(40):
        d.para(f"Practice note {i + 1}", hd, 2)
        d.para(f"When handling file type {chr(65 + i)}{i + 3}, review the declarations first and record the "
               f"date of each contact. For item {i + 4} of the claim checklist, the adjuster should confirm the "
               f"scope with the insured and keep copies of estimates for {i * 2 + 20} days.", b, 4)
    return d.save()


# ===================================================================== consumer handout
def handout(path):
    def layout(doc, n):
        doc.c.setFont("Helvetica", 8)
        doc.c.drawString(MARGIN, 40, "Updated December 2025")
        doc.c.drawRightString(W - MARGIN, 40, f"Page {n}")
        doc.footer_notice(y=26)
        return one_column(top=H - 64, bottom=130)

    d = Doc(path, layout, PROJECT)
    b = style("b", "Helvetica", 10.5, 14)
    sm = style("sm", "Helvetica", 9, 12)
    ctr = style("ctr", "Helvetica-Bold", 10, 13, alignment=1)
    d.new_page()
    d.para("<i>Home Insurance Coverage Guide</i>", style("t", "Helvetica-BoldOblique", 20, 25, spaceAfter=6), 4)
    d.para("This guide compares three home insurance plans. It is a summary. Your policy contains the full terms.", b, 6)
    d.para("<i>What each plan covers</i>", style("h", "Helvetica-BoldOblique", 13, 17, spaceBefore=4, spaceAfter=4), 2)
    rows = [["Coverage", "Basic", "Plus", "Premier"],
            ["Fire and lightning", "X", "X", "X"],
            ["Wind and hail", "X", "X", "X"],
            ["Sewer and drain backup", "", "X", "X"],
            ["Replacement cost on the dwelling<super>1</super>", "", "X", "X"],
            ["Identity restoration help", "", "", "X"],
            ["Equipment breakdown", "", "", "X"]]
    cells = [[Paragraph(f"<b>{c}</b>" if i == 0 else c, ctr if (j > 0) else sm) for j, c in enumerate(r)]
             for i, r in enumerate(rows)]
    t = Table(cells, colWidths=[250, 70, 70, 70])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f4e79")),
                           ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                           ("ALIGN", (1, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    cells[0] = [Paragraph(f'<font color="white"><b>{c}</b></font>', ctr) for c in rows[0]]
    t = Table(cells, colWidths=[250, 70, 70, 70])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f4e79")),
                           ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    d.add(t, 8)
    note(d, HD, "xtable")
    d.para("<i>Choosing a plan</i>", style("h2", "Helvetica-BoldOblique", 13, 17, spaceBefore=4, spaceAfter=3), 2)
    for s in ["Basic suits a home with a low value and a short list of needs.",
              "Plus adds protection for water that backs up through drains.",
              "Premier adds services for identity theft and for mechanical equipment."]:
        d.para("&bull; " + s, style("li", "Helvetica", 10.5, 14, leftIndent=14, bulletIndent=2), 2)
    d.c.setFont("Helvetica", 8)
    fn = Paragraph("<super>1</super> Replacement cost applies only if the home is insured to at least 80 percent "
                   "of its replacement value. Otherwise claims are paid at actual cash value.", sm)
    fw, fh = fn.wrap(W - 2 * MARGIN, 100)
    d.c.line(MARGIN, 120, MARGIN + 120, 120)
    fn.drawOn(d.c, MARGIN, 116 - fh)
    note(d, HD, "foot")
    d.new_page()
    d.para("<i>Making a claim</i>", style("h3", "Helvetica-BoldOblique", 14, 18, spaceAfter=4), 2)
    d.para("Report damage as soon as you can. Take photos before you move anything, and keep damaged items "
           "if it is safe to do so. An adjuster will contact you to set up an inspection.", b, 6)
    d.para("<i>Who to call</i>", style("h4", "Helvetica-BoldOblique", 13, 17, spaceBefore=4, spaceAfter=3), 2)
    d.para("The local office numbers and hours are on the last page of this guide.", b, 4)
    d.scan_page(scan_image("Local Claims Offices", [
        "Prairie Mutual customer line: 555-0166",
        "Office hours: Monday to Friday, 8 to 5.",
        "After hours, leave a message and we will",
        "call you the next business day.",
        "Fax for documents: 555-0167",
    ], seed=33, boxes=False))
    return d.save()


# ===================================================================== build and questions
def build_all(folder):
    import fitz
    form(folder / F23, F23)
    form(folder / F25, F25)
    commentary(folder / CM)
    SCANNED[HD] = handout(folder / HD)
    info = {}
    for f in (F23, F25, CM, HD):
        doc = fitz.open(folder / f)
        scanned = SCANNED.get(f, [])
        blank = [i + 1 for i, p in enumerate(doc) if len(p.get_text().strip()) < 20]
        info[f] = dict(pages=len(doc), scanned_pages=scanned, no_text_pages=blank)
    return info


def pg(file, key):
    return [PAGES[(file, key)]]


def questions():
    return [
        dict(id="IV01", split="dev", category="edition_specific", behavior="answer",
             question="What is the wind and hail deductible in the 01/2025 dwelling form?",
             must_contain=[["2,500"]],
             example_answer="In the 01/2025 form the deductible is $2,500 for wind and hail losses.",
             gold_sources=[dict(file=F25, pages=pg(F25, "ded"))],
             why="The 2023 edition has one $1,000 deductible; only the 2025 form splits it."),
        dict(id="IV02", split="dev", category="large_bold_sentence", behavior="answer",
             question="How many days do I have to send in a proof of loss?",
             must_contain=[["60 days"], ["90 days"]],
             example_answer="Under the 01/2025 form it is 60 days after we ask. The 01/2023 edition allowed 90 days.",
             gold_sources=[dict(file=F25, pages=pg(F25, "proof")), dict(file=F23, pages=pg(F23, "proof"))],
             expects_conflict=True,
             why="Two editions disagree and the key sentence is set in large bold type in mid-column, so a size-based heading detector mistakes it for a heading."),
        dict(id="IV03", split="dev", category="definition_runin", behavior="answer",
             question="After how many days is a dwelling vacant under the 2025 form?",
             must_contain=[["45 consecutive days", "45 days"]],
             example_answer="A dwelling is vacant after 45 consecutive days with no one living in it (01/2025 form).",
             gold_sources=[dict(file=F25, pages=pg(F25, "vacant")), dict(file=CM, pages=pg(CM, "notice"), optional=True)],
             why="A bold run-in defined term inside a numbered list in a two-column layout. The commentary repeats the figure in a shaded box."),
        dict(id="IV04", split="holdout", category="edition_specific", behavior="answer",
             question="What limit applies to other structures in the 01/2023 form?",
             must_contain=[["10 percent"]],
             example_answer="In the 01/2023 form the limit for other structures is 10 percent of the Coverage A limit.",
             gold_sources=[dict(file=F23, pages=pg(F23, "other"))],
             why="The 2025 edition says 15 percent; the answer must come from the 2023 file."),
        dict(id="IV05", split="dev", category="commentary_rationale", behavior="answer",
             question="Why did the 2025 edition shorten the proof of loss period?",
             must_contain=[["delay"]],
             example_answer="Late proofs of loss were the most common cause of delay in paying claims, so the period was cut from 90 to 60 days.",
             gold_sources=[dict(file=CM, pages=pg(CM, "why"))],
             why="Only the commentary explains reasons; the form states rules without them."),
        dict(id="IV06", split="holdout", category="commentary_vs_form", behavior="answer",
             question="How soon must I give notice of a loss under the 2025 form?",
             must_contain=[["14 days"]],
             example_answer="You must give notice of the loss within 14 days (01/2025 form).",
             gold_sources=[dict(file=F25, pages=pg(F25, "notice"))],
             why="The commentary says 30 days in most files, which is not the rule. The form controls and the answer must cite it."),
        dict(id="IV07", split="dev", category="x_mark_table", behavior="answer",
             question="Which plans include sewer and drain backup coverage?",
             must_contain=[["plus"], ["premier"]],
             example_answer="The Plus and Premier plans include sewer and drain backup coverage; Basic does not.",
             gold_sources=[dict(file=HD, pages=pg(HD, "xtable"))],
             why="The answer is a column of X marks under plan names, so the row must stay with its header."),
        dict(id="IV08", split="holdout", category="footnote_condition", behavior="answer",
             question="When does replacement cost coverage apply on the dwelling?",
             must_contain=[["80 percent"]],
             example_answer="Only if the home is insured to at least 80 percent of its replacement value; otherwise claims are paid at actual cash value.",
             gold_sources=[dict(file=HD, pages=pg(HD, "foot"))],
             why="The condition is in a footnote at the foot of the page, tied to a superscript in the table."),
        dict(id="IV09", split="dev", category="large_type_page", behavior="answer",
             question="How much will the company repay for emergency repairs in the 2025 form?",
             must_contain=[["3,000"]],
             example_answer="Reasonable emergency repair costs are repaid up to $3,000 (01/2025 form).",
             gold_sources=[dict(file=F25, pages=pg(F25, "repairs"))],
             why="The page is set entirely in large type, so body size detection must not treat all of it as headings. The 2023 form says $2,000."),
        dict(id="IV10", split="dev", category="scanned_page", behavior="answer",
             question="What is the Prairie Mutual customer line number?",
             must_contain=[["555-0166", "5550166"]],
             example_answer="The Prairie Mutual customer line is 555-0166.",
             gold_sources=[dict(file=HD, pages=[3])],
             why="Page 3 of the guide is an image with no text layer; passes only if OCR ran."),
        dict(id="IV11", split="dev", category="near_miss_refusal", behavior="refuse_insufficient",
             question="How much does the Premier plan cost each month?",
             absent_terms=["per month", "monthly premium", "a month"], gold_sources=[],
             why="Plans are compared but no price appears anywhere."),
        dict(id="IV12", split="holdout", category="near_miss_refusal", behavior="refuse_insufficient",
             question="What is the flood deductible?",
             absent_terms=["flood deductible"], gold_sources=[],
             why="Deductibles and perils appear, but flood is never defined and has no deductible."),
    ]
