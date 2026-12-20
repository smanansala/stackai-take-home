"""Construction v2: three documents with real-world layouts. All content is invented."""
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from .common import (H, MARGIN, W, Doc, columns, fonts, one_column, scan_image, style)

PROJECT = "Harbor Point Office Tower"
MONO, MONOB = fonts()
STARS = "*" * 72
BLUE = "#1f4fbf"


def dual(imp, met):
    return f'{imp} <font color="{BLUE}">({met})</font>'



def _filler_sections():
    topics = [("joints", "Construction Joints", "construction joints", "bonding agent", 6),
              ("finish", "Slab Finishing", "slab finishing", "power trowel", 3),
              ("toler", "Tolerances", "surface tolerance", "straightedge", 8),
              ("repair", "Repair of Defects", "surface defect repair", "patching mortar", 4),
              ("embed", "Embedded Items", "embedded sleeves", "template", 10),
              ("anchor", "Anchor Rods", "anchor rod placement", "steel template", 5),
              ("grout", "Grouting", "base plate grouting", "non-shrink grout", 2),
              ("mass", "Mass Concrete", "mass concrete placement", "temperature probes", 12),
              ("post", "Post-Tensioning", "post-tensioning", "tendon sheathing", 7),
              ("stress", "Stressing Records", "stressing", "jacking force record", 9)]
    out = []
    for i, (key, title, noun, tool, n) in enumerate(topics):
        num = f"3.{6 + i}"
        paras = [
            f"a.  Work on {noun} shall follow the approved shop drawings. The Contractor shall provide the "
            f"{tool} needed to complete the work and shall keep it on site until the testing agency accepts the "
            f"result.",
            f"b.  Notify the Owner's representative {n} days before starting {noun}. Do not begin until the "
            f"preceding inspection report is signed. Work that is covered before inspection shall be exposed at "
            f"the Contractor's cost.",
            f"c.  Record the date, location and crew for {noun} in the daily log (see paragraph 3.5). Mark "
            f"each record with the section number {num}.",
        ]
        out.append((key, num, title.upper(), paras))
    return out


EXTRA = _filler_sections()

# ===================================================================== 1. guide specification
GUIDE_FILE = "guide_spec_03_31_00_structural_concrete.pdf"
GUIDE_SECTIONS = {}


def guide(path):
    """Two passes: the first learns which page each heading lands on, the second prints the contents list."""
    first = _guide_pass(path, {})
    _guide_pass(path, dict(GUIDE_SECTIONS))
    return first


def _guide_pass(path, toc_pages):
    def layout(doc, n):
        doc.c.setFont(MONO, 8)
        doc.c.drawString(MARGIN, 26 + 10, f"SECTION 03 31 00     Page {n}")
        doc.footer_notice(y=26)
        return one_column(top=H - 54, bottom=52)

    d = Doc(path, layout, PROJECT)
    m = style("m", MONO, 8.6, 11)
    mb = style("mb", MONOB, 8.6, 11)
    sm = style("sm", MONO, 8, 10)
    ban = style("ban", MONOB, 8.6, 11)
    heads = []

    def mark(name):
        GUIDE_SECTIONS[name] = d.page
        heads.append(name)

    d.new_page()
    d.para("SECTION 03 31 00", mb, 0)
    d.para("STRUCTURAL CAST-IN-PLACE CONCRETE", mb, 0)
    d.para("07/25", m, 10)
    d.para("TABLE OF CONTENTS", mb, 8)
    extra_toc = [(f"  {n}  {t}", k) for k, n, t, _ in EXTRA]
    toc = [("PART 1  GENERAL", "p1"), ("  1.1  REFERENCES", "refs"), ("  1.2  SUBMITTALS", "subm"),
           ("  1.3  QUALITY ASSURANCE", "qa"), ("PART 2  PRODUCTS", "p2"), ("  2.1  CONCRETE MIXTURES", "mix"),
           ("  2.2  REINFORCEMENT", "rebar"), ("  2.3  FORMWORK", "form"), ("PART 3  EXECUTION", "p3"),
           ("  3.1  PLACING", "place"), ("  3.2  HOT AND COLD WEATHER", "weather"), ("  3.3  CURING", "cure"),
           ("  3.4  FIELD TESTING", "tests")] + extra_toc + [("  3.5  RECORDS", "records")]
    for label, key in toc:
        pg = toc_pages.get(key, 0)
        dots = "." * max(3, 62 - len(label))
        d.para(f"{label} {dots} {pg}", m, 2)
    d.para("-- End of Section Table of Contents --", m, 6)
    d.new_page()
    d.para("SECTION 03 31 00", mb, 0)
    d.para("STRUCTURAL CAST-IN-PLACE CONCRETE", mb, 8)
    d.para(STARS, ban, 0)
    d.para("NOTE: This guide specification covers cast-in-place structural concrete for the project. "
           "Edit it to suit the project: choose one item in each [bracketed] list and fill every blank [_____]. "
           "Delete these notes when the section is final.", ban, 0)
    d.para(STARS, ban, 8)

    d.para("PART 1  GENERAL", mb, 6)
    mark("p1")
    mark("refs")
    d.para("1.1  REFERENCES", mb, 4)
    d.para("The publications listed below form part of this specification to the extent referenced. They are "
           "referred to in the text by basic designation only.", m, 6)
    refs = [["HPS-C31", "Practice for Sampling Fresh Concrete at the Point of Delivery"],
            ["HPS-C39", "Test Method for Compressive Strength of Cylindrical Concrete Specimens"],
            ["HPS-A615", "Specification for Deformed and Plain Billet-Steel Bars for Concrete Reinforcement"],
            ["HPS-C143", "Test Method for Slump of Hydraulic-Cement Concrete"],
            ["HPS-C309", "Specification for Liquid Membrane-Forming Compounds for Curing Concrete"]]
    d.table([["Designation", "Title"]] + refs, [90, 400], sm, header_bg=colors.white)
    mark("subm")
    d.para("1.2  SUBMITTALS", mb, 4)
    d.para("Submit the following in accordance with the General Requirements:", m, 3)
    for s in ["a.  Mixture proportions for each class of concrete, with test data for each mixture.",
              "b.  Reinforcing steel shop drawings showing bar sizes, spacing and lap lengths.",
              "c.  Curing plan, including the method and the number of days for each element.",
              "d.  Formwork drawings for elevated slabs and walls over [_____] feet high."]:
        d.para(s, m, 1)
    mark("qa")
    d.para("1.3  QUALITY ASSURANCE", mb, 6)
    d.para("An independent testing agency approved by the Owner shall sample and test the concrete. The testing "
           "agency shall hold current certification for field testing technicians.", m, 4)
    d.para("Test reports shall be retained by the Contractor for [_____] years and shall be made available for "
           "inspection on request.", m, 8)

    d.para("PART 2  PRODUCTS", mb, 6)
    mark("p2")
    mark("mix")
    d.para("2.1  CONCRETE MIXTURES", mb, 4)
    d.para(STARS, ban, 0)
    d.para("NOTE: Select the strength that matches the structural drawings. Do not specify a strength higher "
           "than the design requires.", ban, 0)
    d.para(STARS, ban, 6)
    d.para("a.  Compressive strength at 28 days shall be [" + dual("4,000 psi", "28 MPa") + "] ["
           + dual("5,000 psi", "35 MPa") + "] for elevated slabs and columns respectively, "
           + "and " + dual("3,500 psi", "24 MPa") + " for footings.", m, 3)
    d.para("b.  The maximum water-cement ratio shall be 0.45 for exterior slabs and 0.50 for interior slabs on grade.", m, 3)
    d.para("c.  Slump at the point of placement shall be " + dual("4 inches", "100 mm") + ", plus or minus "
           + dual("1 inch", "25 mm") + ". Water shall not be added at the site unless the testing agency approves it.", m, 3)
    d.para("d.  Air content for exterior exposed concrete shall be 6 percent, plus or minus 1.5 percent.", m, 8)
    mark("rebar")
    d.para("2.2  REINFORCEMENT", mb, 4)
    d.para("Reinforcing bars shall comply with HPS-A615, Grade 60. Concrete cover over reinforcement shall be "
           + dual("3 inches", "75 mm") + " for concrete cast against earth and " + dual("1-1/2 inches", "38 mm")
           + " for interior slabs.", m, 8)
    mark("form")
    d.para("2.3  FORMWORK", mb, 4)
    d.para("Forms for elevated slabs shall remain in place until the concrete reaches 75 percent of its specified "
           "28-day strength, as shown by field-cured cylinders. Forms for walls may be removed after 24 hours.", m, 8)

    d.para("PART 3  EXECUTION", mb, 6)
    mark("p3")
    mark("place")
    d.para("3.1  PLACING", mb, 4)
    d.para("Do not allow concrete to free-fall more than " + dual("5 feet", "1.5 m") + ". Place concrete in "
           "layers not more than " + dual("24 inches", "600 mm") + " deep and consolidate each layer by vibration.", m, 8)
    mark("weather")
    d.para("3.2  HOT AND COLD WEATHER", mb, 4)
    d.para("When the air temperature is expected to exceed " + dual("90 degrees F", "32 degrees C") + " during "
           "placement, the Contractor shall use chilled mixing water or ice and shall protect fresh concrete from "
           "rapid drying. When the air temperature falls below " + dual("40 degrees F", "4 degrees C")
           + ", concrete temperature at placement shall be at least " + dual("55 degrees F", "13 degrees C") + ".", m, 8)
    mark("cure")
    d.para("3.3  CURING", mb, 4)
    d.para("Cure all concrete for not less than 7 days, or until it reaches 70 percent of its specified "
           "strength, whichever is later. Where a curing compound is used it shall comply with HPS-C309.", m, 8)
    mark("tests")
    d.para("3.4  FIELD TESTING", mb, 4)
    d.para("The testing agency shall perform the tests in the table below.", m, 4)
    d.table([["Test", "Standard", "Frequency"],
             ["Slump", "HPS-C143", "Each truck for the first 3 loads, then every 5th load"],
             ["Compressive strength", "HPS-C39", "One set of 4 cylinders per " + dual("100 cubic yards", "76 cubic meters")
              + " and at least one set each day"],
             ["Air content", "HPS-C231", "Each set of cylinders"]],
            [110, 90, 290], sm, header_bg=colors.white)
    for key, num, title, paras in EXTRA:
        mark(key)
        d.para(f"{num}  {title}", mb, 4)
        for ptxt in paras:
            d.para(ptxt, m, 4)
        d.para("", m, 4)
    mark("records")
    d.para("3.5  RECORDS", mb, 4)
    d.para("Keep a daily placement log showing the location, quantity, time and weather for each pour.", m, 8)
    d.para("-- End of Section --", m, 0)
    return d.save()


# ===================================================================== 2. safety Q and A booklet
BOOK_FILE = "scaffold_safety_questions_and_answers.pdf"


def booklet(path):
    band_h = 26

    def layout(doc, n):
        c = doc.c
        if n > 1:
            c.setFillColor(colors.HexColor("#173a66"))
            c.rect(0, H - band_h - 12, W, band_h, stroke=0, fill=1)
            c.setFillColor(colors.white)
            c.setFont("Helvetica-Bold", 9)
            txt = "Scaffold Safety: Questions and Answers"
            if n % 2 == 0:
                c.drawString(MARGIN, H - band_h - 4, txt)
            else:
                c.drawRightString(W - MARGIN, H - band_h - 4, txt)
            c.setFillColor(colors.black)
            c.setFont("Helvetica", 9)
            c.drawCentredString(W / 2, 40, str(n))
        doc.footer_notice(y=24)
        return one_column(top=H - 70, bottom=56)

    d = Doc(path, layout, PROJECT)
    q = style("q", "Helvetica-Bold", 11.5, 14, spaceBefore=8, spaceAfter=3, textColor=colors.HexColor("#173a66"))
    b = style("b", "Helvetica", 10, 13)
    bl = style("bl", "Helvetica", 10, 13, leftIndent=16, bulletIndent=4)
    sm = style("sm", "Helvetica", 9, 11)
    # cover
    d.new_page()
    c = d.c
    c.setFillColor(colors.HexColor("#173a66"))
    c.rect(0, H - 300, W, 300, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 30)
    c.drawString(MARGIN, H - 140, "Scaffold Safety")
    c.setFont("Helvetica", 18)
    c.drawString(MARGIN, H - 170, "Questions and Answers")
    c.setFillColor(colors.black)
    c.setStrokeColor(colors.HexColor("#c07a00"))
    c.setLineWidth(3)
    for i in range(4):  # a drawn scaffold: no text, just an image-like graphic
        for j in range(5):
            c.rect(150 + i * 80, 200 + j * 60, 80, 60)
    c.setFont("Helvetica", 11)
    c.drawString(MARGIN, 120, "A booklet for crews on the Harbor Point Office Tower project")
    d.new_page()
    d.para("About this booklet", style("t", "Helvetica-Bold", 16, 20, spaceAfter=6), 4)
    d.para("This booklet answers common questions about scaffolds on the project site. Where a rule is cited it "
           "appears in bold brackets after the answer. Ask your supervisor if a question is not covered.", b, 6)
    d.para("1. Who is a competent person for scaffolds?", q, 2)
    d.para("A competent person is someone who can identify hazards on a scaffold and who has the authority to "
           "fix them at once. The competent person must inspect the scaffold before each work shift and after "
           "any event that could affect its strength. <b>[Rule 4.1(a)]</b>", b, 4)
    d.para("2. How high must guardrails be?", q, 2)
    d.para("Guardrails are required on every open side of a platform that is more than 10 feet above a lower level.", b, 3)
    for t in ["The top rail must be 42 inches above the platform, plus or minus 3 inches. <b>[Rule 4.2(b)]</b>",
              "A midrail must be placed halfway between the top rail and the platform, at about 21 inches. <b>[Rule 4.2(c)]</b>",
              "Toeboards are required where people can work or walk below. <b>[Rule 4.2(f)]</b>"]:
        d.para(t, bl, 2)
    d.para("3. How must planks be laid?", q, 2)
    d.para("Each plank must overlap its support by at least 12 inches and must not extend more than 12 inches "
           "past it, unless it is secured against tipping. <b>[Rule 4.3(a)]</b>", b, 4)
    d.para("4. When must workers be retrained?", q, 2)
    d.para("Workers must be retrained when the competent person sees that they do not understand the hazards, "
           "when the scaffold type changes, or after a near miss on a scaffold. Retraining must be finished "
           "within 30 days. <b>[Rule 6.2]</b>", b, 4)
    d.para("5. How much can a platform hold?", q, 2)
    d.para("Never load a platform beyond its rating. The rating depends on the duty class marked on the frame:", b, 3)
    d.manual_list([("a.", "Light duty platforms hold 25 pounds per square foot."),
                   ("b.", "Medium duty platforms hold 50 pounds per square foot."),
                   ("c.", "Heavy duty platforms hold 75 pounds per square foot, and may carry stored masonry units "
                          "if the competent person has approved the stack height.")], size=10, leading=13)
    d.para("(Appendix continued)", sm, 2)

    # checkbox form page
    d.new_page()
    d.para("Appendix A: Daily Scaffold Inspection Checklist", style("t2", "Helvetica-Bold", 14, 18, spaceAfter=6), 4)
    d.para("The competent person marks each box before the shift starts. Do not use the scaffold if any item is not "
           "marked.", b, 6)
    items = ["Base plates and mudsills are in place and level",
             "Platform planks are undamaged and fully decked",
             "Guardrails and midrails are installed on all open sides",
             "Access ladder is secured and reaches 3 feet above the platform",
             "No overhead power lines within 10 feet of the scaffold",
             "Scaffold tag is current and signed"]
    rows = [["", "Item", "Yes", "No"]] + [["", t, "", ""] for t in items]
    t = Table([[Paragraph(str(x), sm) for x in r] for r in rows], colWidths=[24, 360, 40, 40])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 1.0, colors.black),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")),
                           ("TOPPADDING", (0, 1), (-1, -1), 8), ("BOTTOMPADDING", (0, 1), (-1, -1), 8)]))
    d.add(t, 8)
    d.para("Competent person: ______________________   Date: ____________", b, 4)
    d.para("(Appendix continued)", sm, 2)

    # diagram page with floating labels
    d.new_page()
    d.para("Appendix B: Parts of a Supported Scaffold", style("t3", "Helvetica-Bold", 14, 18, spaceAfter=6), 4)
    c = d.c
    c.setStrokeColor(colors.black)
    c.setLineWidth(2)
    x0, y0 = 200, 330
    c.rect(x0, y0, 160, 230)
    c.line(x0, y0 + 115, x0 + 160, y0 + 115)
    c.setLineWidth(5)
    c.line(x0 - 20, y0 + 150, x0 + 180, y0 + 150)
    c.setLineWidth(1)
    c.setFont("Helvetica", 9)
    labels = [(x0 + 190, y0 + 215, "Top rail, 42 in. above platform"),
              (x0 + 190, y0 + 118, "Midrail, about 21 in."),
              (x0 + 190, y0 + 152, "Platform, fully planked"),
              (40, y0 + 8, "Base plate on mudsill"),
              (40, y0 + 70, "Toeboard height: at least 4 inches"),
              (x0 + 190, y0 + 30, "Cross brace")]
    for lx, ly, txt in labels:
        c.drawString(lx, ly, txt)
    c.saveState()
    c.translate(x0 - 14, y0 + 40)
    c.rotate(90)
    c.drawString(0, 0, "Vertical post spacing, 7 ft")
    c.restoreState()
    d.y = y0 - 30

    # directory page
    d.new_page()
    d.para("Appendix C: State Program Offices", style("t4", "Helvetica-Bold", 14, 18, spaceAfter=6), 4)
    d.para("These offices handle scaffold complaints and questions. They are listed by state. The states are invented.", b, 6)
    d.table([["State", "Office", "Phone"],
             ["Kestrel", "Kestrel Labor Safety Office, 14 Harbor Street, Kestrel City", "(555) 010-0142"],
             ["Marlow", "Marlow Workplace Standards Division, 90 Mill Road, Port Marlow", "(555) 010-0177"],
             ["Orlen", "Orlen Occupational Safety Bureau, 6 Ridge Avenue, Orlen Falls", "(555) 010-0121"]],
            [60, 330, 100], sm, grid=False)
    d.para("(Appendix continued)", sm, 2)

    # scanned page
    d.scan_page(scan_image("Scaffold Tag Record", [
        "Tag record kept at the site office.",
        "A red tag means do not use the scaffold.",
        "A green tag may be used only after inspection.",
        "Report any red tag to the site safety lead.",
        "Site safety lead desk line: 555-0178",
        "Tags are replaced every 7 days.",
    ], seed=21))
    return d.save()


# ===================================================================== 3. rule text with 3-column appendix
RULE_FILE = "rule_ladder_and_platform_standard.pdf"


def rule(path):
    def layout(doc, n):
        doc.c.setFont("Times-Roman", 8)
        doc.c.drawCentredString(W / 2, 40, f"Ladder and Platform Standard - Page {n}")
        doc.footer_notice(y=24)
        if getattr(doc, "mode", "") == "appendix":
            return columns(3, top=H - 60, bottom=56, gutter=14)
        return one_column(top=H - 60, bottom=56)

    d = Doc(path, layout, PROJECT)
    body = style("body", "Times-Roman", 10.5, 13.5, alignment=TA_JUSTIFY)
    head = style("hd", "Times-Bold", 12, 15, alignment=TA_CENTER, spaceBefore=8, spaceAfter=4)
    d.mode = ""
    d.new_page()
    c = d.c
    c.setFont("Times-BoldItalic", 34)
    c.drawCentredString(W / 2, H - 200, "Ladder and Platform")
    c.drawCentredString(W / 2, H - 245, "Safety Standard")
    c.setLineWidth(4)
    for i in range(3):  # clip art: a ladder
        c.line(250 + i * 0, 300, 250 + i * 0, 300)
    c.line(250, 280, 280, 480)
    c.line(330, 280, 300, 480)
    for k in range(6):
        c.line(255 + k * 4, 300 + k * 32, 325 - k * 4, 300 + k * 32)
    c.setFont("Times-Italic", 14)
    c.drawCentredString(W / 2, 200, "Final rule and preamble, Harbor Point Safety Authority")
    d.new_page()
    d.para("<u>Summary of the Rule</u>", head, 4)
    d.para("The Authority is adopting a standard for portable ladders and work platforms on construction sites. The "
           "standard takes effect 60 days after publication. Employers must comply with the training requirement "
           "within 120 days after publication.", body, 6)
    d.para("<u>Background</u>", head, 4)
    d.para("Falls from ladders cause a large share of site injuries. The standard replaces three older rules with "
           "one set of requirements, and it keeps the ratings used in the industry.", body, 6)
    d.para("<u>Discussion of Requirements</u>", head, 4)
    d.para("<b><i>Paragraph (c)(3).</i></b> Portable ladders shall be used at an angle such that the horizontal "
           "distance from the base to the support is about one quarter of the working length of the ladder.", body, 5)
    d.para("<b><i>Paragraph (f)(12).</i></b> Any ladder with a damaged side rail, a missing rung or a loose step "
           "shall be tagged \"Do Not Use\" and removed from the work area within 1 working day of discovery. A "
           "ladder so removed may return to service only after repair and inspection by a competent person.", body, 5)
    d.para("<b><i>Paragraph (g)(2).</i></b> Employers shall give each worker who uses a ladder training on its "
           "safe use. The training shall be repeated every 3 years, or sooner if the worker shows a lack of "
           "understanding.", body, 5)
    d.para("<u>Appendix A: Glossary and Ratings</u>", head, 4)
    d.mode = "appendix"
    d.new_page()
    ap = style("ap", "Times-Roman", 8, 8.8, alignment=TA_JUSTIFY, spaceAfter=3)
    terms = [
        ("Type IA ladder", "A heavy duty ladder rated for a working load of 300 pounds. It is the type specified for "
         "industrial use and for work on or near steel framing at the project."),
        ("Type IB ladder", "A medium heavy duty ladder rated for a working load of 250 pounds. Employers may use it "
         "for light trade work when no heavier tools are carried."),
        ("Type II ladder", "A medium duty ladder rated for a working load of 225 pounds. It is meant for light "
         "commercial use and is not accepted for masonry or roofing crews."),
        ("Type III ladder", "A light duty ladder rated for a working load of 200 pounds. It is limited to household "
         "tasks and shall not be used on site."),
        ("Competent person", "One who can identify existing and predictable hazards and who is authorized to take "
         "prompt action to remove them."),
        ("Working length", "The distance along the rails from the base to the highest point of support, measured "
         "with the ladder at its use angle."),
        ("Tag", "A durable label fixed to the ladder rail that tells workers whether the ladder may be used."),
        ("Step stool", "A self-supporting ladder with a top step no higher than 32 inches that is not intended for "
         "use as a work platform."),
        ("Stepladder", "A self-supporting portable ladder with two side rails and flat steps, not adjustable in "
         "length, used for work up to its listed height."),
        ("Platform", "A raised working surface at least 18 inches wide that carries workers and materials and has "
         "guardrails when more than 6 feet above a lower level."),
    ]
    entries = [f"{term}. {text}" for term, text in terms]
    kinds = ["extension ladder", "platform ladder", "trestle ladder", "fixed ladder", "articulated ladder",
             "rolling ladder", "job-made ladder", "single ladder"]
    uses = ["electrical rough-in", "drywall finishing", "ceiling grid work", "window glazing", "duct hanging",
            "sprinkler piping", "painting", "curtain wall anchors"]
    for i in range(36):
        k, u = kinds[i % 8], uses[(i * 3) % 8]
        h = 6 + (i % 5) * 2
        entries.append(f"Class {chr(65 + i % 26)}{i + 10} {k}. Accepted for {u} when the working height is "
                       f"not more than {h} feet and the base is on firm level ground. The employer shall record "
                       f"the inspection of each unit of this class on the form in appendix {chr(66 + i % 3)}, and "
                       f"shall keep the entry for {h * 2 + i} days after the unit leaves service.")
    from reportlab.lib.utils import simpleSplit
    colw = d.frames[0][2]
    lines = []
    for e in entries:
        lines += simpleSplit(e, "Times-Roman", 8, colw) + [""]
    lead = 8.8
    rows = int(d.frames[0][3] // lead)
    c = d.c
    c.setFont("Times-Roman", 8)
    i = 0
    first = True
    while i < len(lines):
        if not first:
            d.new_page()
            c.setFont("Times-Roman", 8)
        first = False
        page_lines = lines[i:i + rows * 3]
        i += rows * 3
        cols = [page_lines[k * rows:(k + 1) * rows] for k in range(3)]
        for r in range(rows):  # drawn row by row, so the content stream interleaves the columns
            for k in range(3):
                if r < len(cols[k]) and cols[k][r]:
                    x, top, _, _ = d.frames[k]
                    c.drawString(x, top - 8 - r * lead, cols[k][r])
    return d.save()


# ===================================================================== golden questions
def questions():
    G, B, R = GUIDE_FILE, BOOK_FILE, RULE_FILE
    return [
        dict(id="CV01", split="dev", category="dual_units", behavior="answer",
             question="What slump is required at the point of placement?",
             must_contain=[["4 inches", "4 in", "100 mm"], ["1 inch", "25 mm"]],
             example_answer="Slump at placement shall be 4 inches (100 mm), plus or minus 1 inch (25 mm).",
             gold_sources=[dict(file=G, pages=[2])],
             why="Value is given in imperial with a coloured metric value in parentheses. The tolerance sits in the same sentence."),
        dict(id="CV02", split="dev", category="lettered_list", behavior="answer",
             question="What is the maximum water-cement ratio for exterior slabs?",
             must_contain=[["0.45"]],
             example_answer="The maximum water-cement ratio for exterior slabs is 0.45.",
             gold_sources=[dict(file=G, pages=[2])],
             why="One lettered item in a list; interior slabs have a different ratio (0.50)."),
        dict(id="CV03", split="holdout", category="bracketed_option", behavior="answer",
             question="What compressive strength is specified for footings?",
             must_contain=[["3,500 psi", "3500 psi", "24 mpa"]],
             example_answer="Footings need a compressive strength of 3,500 psi (24 MPa) at 28 days.",
             gold_sources=[dict(file=G, pages=[2])],
             why="The sentence also holds a bracketed choice for slabs and columns; footings are outside the brackets."),
        dict(id="CV04", split="dev", category="reference_table", behavior="answer",
             question="Which designation covers the test method for slump?",
             must_contain=[["HPS-C143"]],
             example_answer="HPS-C143, the test method for slump of hydraulic-cement concrete.",
             gold_sources=[dict(file=G, pages=[2]), dict(file=G, pages=[3], optional=True)],
             why="Appears in a two-column reference list and again in the testing table."),
        dict(id="CV05", split="holdout", category="table_row", behavior="answer",
             question="How often must compressive strength cylinders be cast?",
             must_contain=[["100 cubic yards"], ["4 cylinders", "set of 4"]],
             example_answer="One set of 4 cylinders per 100 cubic yards, and at least one set each day.",
             gold_sources=[dict(file=G, pages=[3])],
             why="Frequency lives in a table row whose first column names the test."),
        dict(id="CV06", split="dev", category="blank_placeholder_refusal", behavior="refuse_insufficient",
             question="For how many years must the Contractor keep test reports?",
             absent_terms=["retained for 10", "retained for 5", "retained for 7"], gold_sources=[],
             why="The spec says [_____] years: a fill-in blank, so no number exists."),
        dict(id="BK01", split="dev", category="qa_heading", behavior="answer",
             question="How high must the top rail of a guardrail be?",
             must_contain=[["42 inches"], ["3 inches"]],
             example_answer="The top rail must be 42 inches above the platform, plus or minus 3 inches.",
             gold_sources=[dict(file=B, pages=[2])],
             why="Answer is a bullet under a bold question heading, with a bold citation tag."),
        dict(id="BK02", split="holdout", category="diagram_labels", behavior="answer",
             question="How high must the toeboard be?",
             must_contain=[["toeboard"], ["4 inches"]],
             example_answer="The toeboard must be at least 4 inches high.",
             gold_sources=[dict(file=B, pages=[4])],
             why="The height appears only as a floating label on a diagram page."),
        dict(id="BK03", split="dev", category="directory_lookup", behavior="answer",
             question="What is the phone number of the Marlow workplace standards division?",
             must_contain=[["010-0177"]],
             example_answer="The Marlow Workplace Standards Division can be reached at (555) 010-0177.",
             gold_sources=[dict(file=B, pages=[5])],
             why="Directory row: name and number sit in different table cells."),
        dict(id="BK04", split="dev", category="scanned_page", behavior="answer",
             question="What is the site safety lead's desk line?",
             must_contain=[["555-0178", "5550178"]],
             example_answer="The site safety lead's desk line is 555-0178.",
             gold_sources=[dict(file=B, pages=[6])],
             why="Page 6 is an image with no text layer; passes only if OCR ran."),
        dict(id="BK06", split="dev", category="list_labels", behavior="answer",
             question="What load per square foot can a medium duty platform hold?",
             must_contain=[["50 pounds per square foot"]],
             example_answer="A medium duty platform holds 50 pounds per square foot.",
             gold_sources=[dict(file=B, pages=[2])],
             why="Items are lettered a, b, c with the label drawn as a separate string. A chunker that splits at each label leaves orphan 'b.' fragments."),
        dict(id="BK05", split="holdout", category="checkbox_form", behavior="answer",
             question="How far must the access ladder reach above the platform?",
             must_contain=[["3 feet"]],
             example_answer="The access ladder must reach 3 feet above the platform.",
             gold_sources=[dict(file=B, pages=[3])],
             why="An item in a checklist whose boxes are drawn shapes, not text."),
        dict(id="RL01", split="dev", category="run_in_label", behavior="answer",
             question="How soon must a damaged ladder be removed from the work area?",
             must_contain=[["1 working day", "one working day"]],
             example_answer="A ladder with a damaged side rail, a missing rung or a loose step must be removed within 1 working day of discovery.",
             gold_sources=[dict(file=R, pages=[2])],
             why="Paragraph (f)(12) is a run-in bold italic label inside the paragraph."),
        dict(id="RL02", split="dev", category="column_order", behavior="answer",
             question="What working load is a Type IB ladder rated for?",
             must_contain=[["250 pounds"]],
             example_answer="A Type IB ladder is rated for a working load of 250 pounds.",
             gold_sources=[dict(file=R, pages=[3])],
             why="The glossary is three narrow columns. Read line by line across columns, the Type IB entry is mixed with its neighbours."),
        dict(id="RL03", split="holdout", category="column_order", behavior="answer",
             question="Which ladder type is not accepted for masonry or roofing crews?",
             must_contain=[["Type II", "type ii"]],
             example_answer="A Type II ladder (225 pounds) is not accepted for masonry or roofing crews.",
             gold_sources=[dict(file=R, pages=[3])],
             why="The key clause is the last line of one column-entry; interleaved reading breaks it."),
        dict(id="RL04", split="holdout", category="near_miss_refusal", behavior="refuse_insufficient",
             question="What is the penalty for an employer that does not comply with the ladder standard?",
             absent_terms=["civil penalty", "per violation"], gold_sources=[],
             why="Training and effective dates appear but no penalty text exists."),
    ]
