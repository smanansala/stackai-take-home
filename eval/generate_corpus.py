#!/usr/bin/env python3
"""Generate the synthetic test corpora for the evaluation harness.

Two scenarios, each a folder of PDFs with planted facts:
  corpus/construction/   Harbor Point Office Tower (project documents)
  corpus/insurance/      Prairie Mutual Insurance (policy and claims documents)

Everything here is invented. Every text page carries a footer saying so.
Each corpus has one scanned page (an image with no text layer) to exercise OCR.

The output is deterministic, so regenerating it does not change the golden sets.
Also writes corpus/MANIFEST.json (page counts and scanned pages) used by `harness.py validate`.

Usage:  python generate_corpus.py
Needs:  reportlab, pillow
"""
import io
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image as RLImage
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

HERE = Path(__file__).resolve().parent
OUT = HERE / "corpus"


# ---------------------------------------------------------------- content helpers
def H(text):
    return ("h", text)


def S(text):
    return ("s", text)


def P(text):
    return ("p", text)


def T(header, rows, widths):
    return ("t", header, rows, widths)


def SCAN(title, lines):
    return ("scan", title, lines)


# ---------------------------------------------------------------- scenario A: construction
PROJECT_A = "Harbor Point Office Tower"

CONCRETE_SPEC = dict(
    file="03_30_00_cast_in_place_concrete.pdf",
    title="Specification Section 03 30 00: Cast-in-Place Concrete",
    pages=[
        [
            H("Section 03 30 00: Cast-in-Place Concrete"),
            S("Part 1: General"),
            P("1.1 Summary. This section covers cast-in-place concrete for footings, columns, walls and "
              "elevated slabs of the Harbor Point Office Tower, including formwork, reinforcement, "
              "placement, finishing, curing and protection."),
            P("1.2 Submittals. The Contractor shall submit concrete mix designs, reinforcing steel shop "
              "drawings, a curing plan and formwork drawings for review before the related work begins. "
              "Submittal due dates are tracked in the project submittal schedule."),
            P("1.3 Quality Assurance. An independent testing agency, approved by the Owner's "
              "Representative, shall sample and test concrete. One set of four cylinders shall be cast "
              "for each 150 cubic yards of concrete placed, and at least one set for each day of placement."),
            P("1.4 Delivery and Storage. Reinforcing bars shall be stored off the ground on supports and "
              "protected from mud, oil and corrosion until placed."),
        ],
        [
            S("Part 2: Products"),
            P("2.1 Concrete Strength. Minimum compressive strength at 28 days shall be 4,000 psi for "
              "elevated slabs, 5,000 psi for columns and walls, and 3,500 psi for footings."),
            P("2.2 Slump. Maximum slump at the point of placement shall be 4 inches for slabs and 6 inches "
              "for walls. Water shall not be added at the site unless approved by the testing agency."),
            P("2.3 Reinforcement. Reinforcing bars shall be deformed bars conforming to ASTM A615, "
              "Grade 60. Welded wire reinforcement shall conform to ASTM A1064."),
            P("2.4 Accessories. Bar supports, spacers and tie wire shall be provided in sufficient "
              "quantity to hold reinforcement in position during placement."),
        ],
        [
            S("Part 3: Execution"),
            P("3.1 Placement. Concrete shall be placed in continuous lifts and consolidated with "
              "mechanical vibrators. Placement shall not begin until reinforcement, embedded items and "
              "formwork have been inspected."),
            P("3.2 Slab Reinforcement. Elevated slab reinforcement shall be provided as scheduled in "
              "Table 3-A. Spacing is measured on center, each way, top and bottom. Substitution of bar "
              "sizes requires written approval of the Structural Engineer."),
            T(["Level", "Bar size", "Spacing (inches on center)", "Clear cover (inches)"],
              [["Level 2", "#5", "14", "1.5"],
               ["Level 3", "#5", "12", "1.5"],
               ["Level 4", "#6", "10", "1.5"],
               ["Roof", "#4", "16", "1.5"]],
              [1.3, 1.2, 2.4, 1.8]),
            Spacer(1, 10) and P("Table 3-A: Elevated slab reinforcement."),
            P("3.3 Cold Weather. When the air temperature is expected to fall below 40 degrees "
              "Fahrenheit, the Contractor shall follow the cold weather concreting procedures in the "
              "approved plan."),
        ],
        [
            P("3.4 Curing and Protection."),
            P("3.4.1 Begin curing immediately after finishing. Protect fresh concrete from rain, wind "
              "and rapid drying."),
            P("3.4.2 Maintain the concrete in a moist condition for a minimum of 7 days after placement, "
              "using wet coverings, curing compound or ponding."),
            S("Part 4: Formwork Removal"),
            P("4.1 General. Remove formwork without damaging the concrete. Do not use forms as storage "
              "platforms for materials after removal begins."),
            P("4.2 Slab Forms."),
            P("4.2.1 Slab forms shall not be removed until the concrete has reached 75 percent of the "
              "specified 28-day compressive strength, as confirmed by field-cured cylinder tests."),
            P("4.2.2 Reshoring shall be installed immediately after form removal where required by the "
              "Structural Engineer."),
        ],
    ],
)

SAFETY_MANUAL = dict(
    file="site_safety_manual.pdf",
    title="Site Safety Manual",
    scanned=[5],
    pages=[
        [
            H("Site Safety Manual"),
            S("1. Purpose and Scope"),
            P("1.1 This manual sets minimum safety requirements for all workers, subcontractors and "
              "visitors at the Harbor Point Office Tower project. Where a subcontractor's own program is "
              "stricter, the stricter requirement applies."),
            S("2. Responsibilities"),
            P("2.1 The Site Safety Officer enforces this manual, conducts weekly inspections and may stop "
              "any work considered unsafe."),
            P("2.2 Supervisors shall hold a short safety talk with their crews at the start of each week."),
            P("2.3 Injury Reporting. Report every injury, however minor, to the Site Safety Officer "
              "within 1 hour. A written incident report shall be submitted within 24 hours."),
        ],
        [
            S("3. Fall Protection"),
            P("3.1 Fall protection is required wherever a worker is exposed to an unprotected edge or "
              "opening 6 feet or more above a lower level."),
            P("3.2 Ladders shall extend at least 3 feet above the landing and be secured at the top."),
            S("3.3 Hot Work"),
            P("3.3.1 A hot work permit is required for welding, cutting and grinding outside the "
              "fabrication shop."),
            P("3.3.2 A fire watch shall remain in the area for 30 minutes after hot work ends."),
        ],
        [
            S("4. Personal Protective Equipment"),
            P("4.1 General PPE. All site workers shall wear a hard hat, safety glasses, a high-visibility "
              "vest and steel-toe boots at all times. Gloves shall be worn when handling sharp or "
              "abrasive materials."),
            P("4.2 Hearing protection is required where noise exceeds 85 decibels."),
            P("4.3 Damaged or worn PPE shall be replaced before work continues."),
        ],
        [
            S("5. Scaffolds"),
            P("5.1 Scaffolds shall be erected, moved and dismantled only under the supervision of a "
              "competent person."),
            P("5.2 Guardrails shall be installed on all open sides of a platform that is more than 10 "
              "feet above a lower level, with the top rail 42 inches above the platform."),
            P("5.3 Additional PPE on Scaffolds. In addition to the general PPE in Section 4.1, workers on "
              "a scaffold shall wear a full-body harness with lanyard when working 10 feet or more above "
              "the lower level."),
            P("5.4 Scaffolds shall be inspected by the competent person before each work shift."),
        ],
        [
            SCAN("Emergency Information",
                 ["Emergency assembly point: North parking lot, Gate C.",
                  "Site Safety Officer after-hours line: 555-0142.",
                  "In an emergency, call 911 first, then notify the Site Safety Officer."]),
        ],
    ],
)

MASONRY_SUBCONTRACT = dict(
    file="masonry_subcontract.pdf",
    title="Masonry Subcontract Agreement",
    pages=[
        [
            H("Masonry Subcontract Agreement"),
            P("This Agreement is made between Harbor Point Constructors LLC (the Contractor) and Keystone "
              "Masonry LLC (the Subcontractor) for masonry work at the Harbor Point Office Tower, Kansas "
              "City, Missouri."),
            S("Article 1: Scope of Work"),
            P("1.1 The Subcontractor shall furnish all labor, materials and equipment for exterior brick "
              "veneer, interior concrete masonry units and related flashing, as described in "
              "Specification Sections 04 20 00 and 04 05 13."),
            S("Article 2: Contract Sum"),
            P("2.1 The Contract Sum is $482,500, subject to additions and deductions made by written "
              "change order."),
        ],
        [
            S("Article 3: Payment"),
            P("3.1 The Subcontractor shall submit a pay application on the 25th day of each month for "
              "work completed to that date."),
            P("3.2 The Contractor shall pay the Subcontractor within 30 days after the Owner approves "
              "the pay application."),
            P("3.3 Retainage. The Contractor shall withhold retainage of 10 percent of each payment until "
              "the work is 50 percent complete, and 5 percent of each payment after that point."),
            P("3.4 Final payment shall be made after completion, acceptance and receipt of lien waivers."),
        ],
        [
            S("Article 4: Time and Delays"),
            P("4.1 The Subcontractor shall begin work within 5 days of written notice to proceed and shall "
              "complete the work in accordance with the project schedule."),
            P("4.2 Liquidated Damages. If the Subcontractor fails to complete the work by the date stated "
              "in the schedule, the Subcontractor shall pay the Contractor $750 for each calendar day of "
              "delay."),
            S("Article 5: Changes"),
            P("5.1 No change to the scope or Contract Sum is valid unless authorized in writing by the "
              "Owner's Representative before the changed work begins."),
        ],
        [
            S("Article 6: Insurance"),
            P("6.1 The Subcontractor shall carry commercial general liability insurance of not less than "
              "$2,000,000 per occurrence."),
            S("Article 7: Termination"),
            P("7.1 The Contractor may terminate this Agreement for cause if the Subcontractor fails to "
              "correct a default within 7 days after written notice."),
            S("Article 8: Governing Law"),
            P("8.1 This Agreement is governed by the laws of the State of Missouri."),
        ],
    ],
)

RFI_HEADER = ["RFI No.", "Date", "Subject", "Status", "Response"]
RFI_WIDTHS = [0.9, 0.95, 1.9, 0.85, 2.4]
RFI_LOG = dict(
    file="rfi_log.pdf",
    title="RFI Log",
    pages=[
        [
            H("RFI Log: Harbor Point Office Tower"),
            P("Log current as of 2026-04-03. Status values: Open, Answered, Closed, Rejected."),
            T(RFI_HEADER,
              [["RFI-011", "2026-02-20", "Anchor bolt layout at gridline B", "Closed",
                "Use revised drawing S-102."],
               ["RFI-012", "2026-02-27", "Curtain wall anchor spacing", "Closed",
                "Anchors at 24 inches maximum spacing."],
               ["RFI-014", "2026-03-05", "Level 3 slab penetration at gridline C-4", "Answered",
                "Core drill hole maximum 4 inch diameter, at least 12 inches clear of beams. "
                "Answered 2026-03-14."]],
              RFI_WIDTHS),
        ],
        [
            T(RFI_HEADER,
              [["RFI-017", "2026-03-22", "Elevator pit waterproofing detail", "Open",
                "Pending architect response."],
               ["RFI-019", "2026-04-01", "Substitute #6 bars for #5 bars in Level 3 slab", "Rejected",
                "Substitution not approved. Use bars as scheduled in Table 3-A."],
               ["RFI-021", "2026-04-02", "Roof drain locations at gridline F", "Open",
                "Pending mechanical engineer response."]],
              RFI_WIDTHS),
        ],
    ],
)

SUB_HEADER = ["No.", "Description", "Spec section", "Due date", "Status"]
SUB_WIDTHS = [0.5, 2.4, 1.1, 1.1, 1.8]
SUBMITTALS = dict(
    file="submittal_schedule.pdf",
    title="Submittal Schedule",
    pages=[
        [
            H("Submittal Schedule: Harbor Point Office Tower"),
            T(SUB_HEADER,
              [["11", "Concrete mix designs", "03 30 00", "2026-03-10", "Approved"],
               ["12", "Formwork drawings", "03 11 00", "2026-03-17", "Approved"],
               ["13", "Masonry mock-up panel", "04 20 00", "2026-03-24", "In review"],
               ["14", "Rebar shop drawings", "03 21 00", "2026-04-02", "Revise and resubmit"]],
              SUB_WIDTHS),
        ],
        [
            T(SUB_HEADER,
              [["15", "Elevator shop drawings", "14 21 00", "2026-04-15", "Not submitted"],
               ["16", "Waterproofing product data", "07 10 00", "2026-04-20", "Not submitted"]],
              SUB_WIDTHS),
        ],
    ],
)

MINUTES = dict(
    file="weekly_meeting_minutes_2026-03-12.pdf",
    title="Weekly Coordination Meeting Minutes",
    pages=[
        [
            H("Weekly Coordination Meeting Minutes: March 12, 2026"),
            P("Attendees: project manager, superintendent, Site Safety Officer, structural engineer, "
              "masonry foreman."),
            S("Safety"),
            P("The scaffold inspection for the east elevation is scheduled for Friday. The superintendent "
              "reminded all crews that hard hats are required in the laydown yard."),
            S("Schedule"),
            P("The Level 3 slab pour is planned for Monday, March 16, weather permitting. Rebar delivery "
              "for Level 3 is confirmed for Friday, March 13."),
        ],
        [
            S("Procurement"),
            P("Rebar delivery for Level 4 is not yet scheduled. The supplier will confirm after the shop "
              "drawings are approved."),
            P("The masonry mock-up panel will be built the week of March 23."),
            S("Open Items"),
            P("RFI-017 elevator pit waterproofing remains open. The architect has promised a response by "
              "the end of next week."),
        ],
    ],
)

CONSTRUCTION = dict(
    name="construction",
    project=PROJECT_A,
    docs=[CONCRETE_SPEC, SAFETY_MANUAL, MASONRY_SUBCONTRACT, RFI_LOG, SUBMITTALS, MINUTES],
)

# ---------------------------------------------------------------- scenario B: insurance
PROJECT_B = "Prairie Mutual Insurance Company"


def ho3_pages(edition, deductible, proof_days):
    """Homeowners form. The 2022 and 2023 editions differ only in deductible and proof-of-loss days."""
    return [
        [
            H("Homeowners Policy Form HO-3"),
            P(f"Prairie Mutual Insurance Company, Edition {edition}. This form, together with the "
              "declarations and any endorsements, makes up your policy."),
            S("Section I: Property Coverages"),
            P("1. Definitions. In this form, \"you\" means the named insured and \"we\" means Prairie "
              "Mutual Insurance Company. \"Coverage A\" is the dwelling. \"Coverage C\" is personal property."),
            P("2. Coverages. Coverage A insures the dwelling on the residence premises up to the limit "
              "shown in the declarations. Coverage C insures personal property up to 50 percent of the "
              "Coverage A limit. Coverage D, Loss of Use, is limited to 20 percent of the Coverage A limit."),
        ],
        [
            S("Section I: Perils Insured Against"),
            P("3.1 We insure against direct physical loss to covered property unless the loss is "
              "excluded in Section 4."),
            P("3.2 Plumbing Discharge. We cover direct loss caused by sudden and accidental discharge or "
              "overflow of water from a plumbing, heating or air conditioning system, including burst "
              "pipes."),
            P("3.3 Freezing. We cover loss caused by freezing of a plumbing system only if you used "
              "reasonable care to maintain heat in the building, or shut off the water supply and "
              "drained the system."),
            P("3.4 Fire and lightning, windstorm or hail, explosion and theft are covered perils, "
              "subject to the exclusions and the deductible."),
        ],
        [
            S("Section 4: Exclusions"),
            P("4.1 Earth Movement. We do not cover loss caused by earthquake, landslide, mudflow or "
              "sinkhole."),
            P("4.2 Water Damage. We do not cover loss caused by: (a) flood, surface water, waves or "
              "tidal water; (b) water or sewage that backs up through sewers or drains, or overflows "
              "from a sump pump; or (c) water below the surface of the ground."),
            P("4.3 Neglect. We do not cover loss caused by your failure to use reasonable means to save "
              "and preserve property at and after a loss."),
        ],
        [
            S("Section 5: Deductible"),
            P(f"5.1 A {deductible} deductible applies to each loss unless the declarations or an "
              "endorsement shows a different deductible."),
            S("Section 6: Section I Conditions"),
            P("6.1 Duties After Loss. After a loss you must: (a) give prompt notice to us; (b) protect the "
              "property from further damage; (c) in case of theft, promptly give notice to the police "
              "and obtain a police report; and (d) show us the damaged property when we ask."),
            P(f"6.2 Proof of Loss. Send us a signed, sworn proof of loss within {proof_days} days after "
              "our request."),
        ],
        [
            P("6.3 Loss Payment. We will pay you unless another loss payee is named in the declarations."),
            P("6.4 Theft Claims. For a theft loss you must provide an itemized inventory of the stolen "
              "property, with proof of ownership and cost where available."),
            P("6.5 Appraisal. If you and we fail to agree on the amount of loss, either may demand an "
              "appraisal in writing."),
        ],
    ]


HO3_2023 = dict(
    file="HO3_homeowners_form_2023.pdf",
    title="Homeowners Policy Form HO-3, Edition 01/2023",
    pages=ho3_pages("01/2023", "$1,000", 60),
)
HO3_2022_PAGES = ho3_pages("01/2022", "$500", 90)
# The 2022 edition is shorter: its conditions fit on the fourth page.
HO3_2022_PAGES = HO3_2022_PAGES[:3] + [HO3_2022_PAGES[3] + HO3_2022_PAGES[4]]
HO3_2022 = dict(
    file="HO3_homeowners_form_2022.pdf",
    title="Homeowners Policy Form HO-3, Edition 01/2022",
    pages=HO3_2022_PAGES,
)

OH114 = dict(
    file="OH114_ohio_water_backup_endorsement.pdf",
    title="Ohio Endorsement OH-114",
    pages=[
        [
            H("Ohio Endorsement OH-114: Water Backup and Sump Discharge Coverage"),
            P("This endorsement modifies Homeowners Policy Form HO-3 (Edition 01/2023) for policies "
              "issued in Ohio. It forms part of your policy."),
            P("1. Section I Exclusion 4.2(b) is amended. We cover direct loss caused by water or sewage "
              "that backs up through sewers or drains, or that overflows from a sump pump, up to $10,000 "
              "for each occurrence."),
            P("2. All other exclusions in Section 4.2, including flood and surface water, remain in effect."),
        ],
        [
            P("3. Optional Higher Limit. You may choose a limit of $25,000 for each occurrence for an "
              "additional premium shown in the declarations."),
            P("4. The deductible shown in the declarations applies to loss under this endorsement."),
            P("5. This endorsement applies only to policies issued in Ohio."),
        ],
    ],
)

OH_SCHEDULE = dict(
    file="OH_state_deductible_schedule.pdf",
    title="Ohio State Deductible Schedule",
    pages=[
        [
            H("Ohio State Deductible Schedule"),
            P("This schedule applies to Homeowners Policy Form HO-3 policies issued in Ohio and shows "
              "the deductible for each type of loss."),
            T(["Peril", "Deductible"],
              [["Wind and hail", "2% of the Coverage A limit"],
               ["Fire and lightning", "$1,000"],
               ["Theft", "$1,000"],
               ["Sudden and accidental water discharge", "$1,000"],
               ["Earthquake", "Not covered"]],
              [3.6, 3.0]),
        ],
    ],
)

CLAIMS_GUIDELINES = dict(
    file="claims_handling_guidelines.pdf",
    title="Claims Handling Guidelines",
    scanned=[4],
    pages=[
        [
            H("Claims Handling Guidelines"),
            P("Prairie Mutual Insurance Company. These guidelines apply to all property claims handled by "
              "claims staff."),
            S("1. Purpose"),
            P("1.1 These guidelines describe how claims staff receive, document, evaluate and settle "
              "property claims fairly and consistently."),
            S("2. Acknowledgement and Contact"),
            P("2.1 Acknowledge every new claim within 2 business days of receipt."),
            P("2.2 Contact the policyholder within 5 business days to explain the process and request "
              "documents."),
        ],
        [
            S("3. Documentation for Water Damage Claims"),
            P("3.1 Collect photographs of the damage, a plumber's report where a pipe failed, and the date "
              "of loss."),
            P("3.2 Confirm which policy form edition and which endorsements apply before deciding coverage."),
            S("4. Settlement Authority"),
            T(["Role", "Settlement authority"],
              [["Adjuster", "Up to $15,000"],
               ["Senior adjuster", "Up to $50,000"],
               ["Claims manager", "Over $50,000"]],
              [3.0, 3.0]),
        ],
        [
            S("5. Fraud Indicators"),
            P("5.1 Refer a claim to the special investigations unit when the loss is reported long after "
              "the date of loss, when documents are inconsistent, or when the policyholder cannot explain "
              "the loss."),
            S("6. Privacy"),
            P("6.1 Never disclose a claimant's personal information, including home address, telephone "
              "number or financial details, to a third party. Direct such requests to the privacy office."),
        ],
        [
            SCAN("Appendix A: Contacts",
                 ["After-hours claims line: 1-800-555-0199.",
                  "Use the after-hours line for emergencies such as fire or major water loss.",
                  "All other claims questions go to the claims office during business hours."]),
        ],
    ],
)

BULLETIN = dict(
    file="regulatory_bulletin_2024_07.pdf",
    title="Insurance Department Bulletin 2024-07",
    pages=[
        [
            H("Insurance Department Bulletin 2024-07"),
            P("Subject: Timely payment of undisputed claims. This is a synthetic bulletin created for "
              "software testing and is not a real regulatory document."),
            P("1. Insurers shall pay the undisputed amount of a property claim within 21 days after "
              "receiving proof of loss."),
            P("2. Where payment is delayed beyond 21 days, the insurer shall notify the policyholder in "
              "writing and state the reason."),
            P("3. This bulletin replaces Bulletin 2022-11."),
        ],
    ],
)

HO4_RENTERS = dict(
    file="HO4_renters_form_2023.pdf",
    title="Renters Policy Form HO-4, Edition 01/2023",
    pages=[
        [
            H("Renters Policy Form HO-4"),
            P("Prairie Mutual Insurance Company, Edition 01/2023. This form insures the personal property "
              "of tenants."),
            S("Section I: Perils Insured Against"),
            P("1. We cover sudden and accidental discharge or overflow of water from a plumbing system, "
              "including burst pipes, that damages your personal property."),
            P("2. Freezing. We cover loss caused by freezing of plumbing only if heat was maintained in "
              "your unit. If the unit has been vacant for more than 30 consecutive days, freezing is not "
              "covered."),
        ],
        [
            S("Section 3: Exclusions"),
            P("3.1 We do not cover loss caused by flood, surface water, or water that backs up through "
              "sewers or drains."),
            S("Section 4: Deductible"),
            P("4.1 A $500 deductible applies to each loss."),
        ],
    ],
)

INSURANCE = dict(
    name="insurance",
    project=PROJECT_B,
    docs=[HO3_2023, HO3_2022, OH114, OH_SCHEDULE, CLAIMS_GUIDELINES, BULLETIN, HO4_RENTERS],
)


# ---------------------------------------------------------------- filler documents (distractors)
# Same structure as the real documents, different numbers and topics. Seeded, so output is deterministic.
# Each question's expected facts must stay unique to its gold pages: `harness.py validate` warns otherwise.
UNITS = ["inches", "feet", "millimeters"]
WHERES = ["each connection", "any 10 foot length", "the finished surface", "each floor level", "each joint"]
DOCS = ["product data", "samples", "shop drawings", "an installation plan", "test reports"]


def pick_n(rnd, lo, hi, avoid=()):
    while True:
        n = rnd.randint(lo, hi)
        if n not in avoid:
            return n


def spec_clause(rnd, x, i, nouns, standards, roles, avoid):
    noun, role, std = rnd.choice(nouns), rnd.choice(roles), rnd.choice(standards)
    n = pick_n(rnd, 3, 48, avoid)
    t = rnd.randrange(8)
    if t == 0:
        return f"{x}.{i} Conformance. The {noun} shall conform to {std}. Substitutions require written approval of the {role}."
    if t == 1:
        return f"{x}.{i} Tolerances. The maximum deviation for the {noun} shall be {n} {rnd.choice(UNITS)}, measured at {rnd.choice(WHERES)}."
    if t == 2:
        return f"{x}.{i} Submittals. Submit {rnd.choice(DOCS)} for the {noun} at least {n} days before the related work begins."
    if t == 3:
        return f"{x}.{i} Testing. An independent agency shall test the {noun} at a frequency of one test for each {n * 10} square feet."
    if t == 4:
        return f"{x}.{i} Storage. Store the {noun} off the ground and protected from moisture. Damaged material shall be removed from the site."
    if t == 5:
        return f"{x}.{i} Inspection. The {role} shall inspect the {noun} before it is covered. Give {n} hours notice before inspection is needed."
    if t == 6:
        return f"{x}.{i} Temperature. Do not install the {noun} when the ambient temperature is below {n + 20} degrees Fahrenheit."
    return f"{x}.{i} Warranty. The Contractor shall warrant the {noun} against defects for {pick_n(rnd, 1, 10, avoid)} years from substantial completion."


def gen_spec(rnd, number, title, nouns, standards, avoid):
    roles = ["Architect", "Owner's Representative", "Structural Engineer", "testing agency"]
    parts = ["Part 1: General", "Part 2: Products", "Part 3: Execution", "Part 3: Execution (continued)"]
    pages = []
    for pi, part in enumerate(parts, start=1):
        els = [H(f"Section {number}: {title}")] if pi == 1 else []
        els.append(S(part))
        for i in range(1, rnd.randint(4, 5)):
            els.append(P(spec_clause(rnd, pi, i, nouns, standards, roles, avoid)))
        pages.append(els)
    return dict(file=f"{number.replace(' ', '_')}_{title.lower().replace(' ', '_')}.pdf",
                title=f"Specification Section {number}: {title}", pages=pages)


SPEC_TOPICS = [
    ("05 12 00", "Structural Steel Framing", ["structural steel members", "anchor bolts", "high-strength bolts", "welded connections"], ["ASTM A992", "ASTM A325", "AWS D1.1"]),
    ("05 50 00", "Metal Fabrications", ["steel stair stringers", "handrails", "lintels", "embedded plates"], ["ASTM A36", "ASTM A123"]),
    ("06 10 00", "Rough Carpentry", ["wood blocking", "plywood sheathing", "treated lumber"], ["PS 1", "AWPA U1"]),
    ("07 21 00", "Thermal Insulation", ["rigid insulation boards", "batt insulation", "spray foam"], ["ASTM C578", "ASTM C665"]),
    ("07 52 00", "Modified Bituminous Roofing", ["base sheet", "cap sheet", "roof flashing", "roof drains"], ["ASTM D6164", "FM 4470"]),
    ("07 92 00", "Joint Sealants", ["sealant backer rod", "silicone sealant", "joint primer"], ["ASTM C920"]),
    ("08 11 13", "Hollow Metal Doors and Frames", ["door frames", "door hardware", "fire rated doors"], ["ANSI A250.8", "NFPA 80"]),
    ("08 44 13", "Glazed Aluminum Curtain Walls", ["curtain wall anchors", "glazing units", "aluminum mullions"], ["AAMA 501", "ASTM E330"]),
    ("09 29 00", "Gypsum Board", ["gypsum panels", "metal studs", "joint compound"], ["ASTM C1396", "GA-216"]),
    ("09 91 00", "Painting", ["primer coat", "finish coat", "wall coverings"], ["MPI 1", "SSPC-SP 6"]),
    ("22 11 00", "Facility Water Distribution", ["copper piping", "pipe hangers", "isolation valves"], ["ASTM B88", "ASME B16.22"]),
    ("23 05 00", "HVAC General Requirements", ["ductwork", "air handling units", "duct insulation"], ["SMACNA", "ASHRAE 90.1"]),
    ("26 05 00", "Electrical General Requirements", ["conduit", "wiring", "panelboards"], ["NEC", "UL 67"]),
]


def make_sub(trade, sub, sum_, r1, r2, pct, ld, cgl, notice, cure):
    return dict(file=f"{trade.lower()}_subcontract.pdf", title=f"{trade} Subcontract Agreement", pages=[
        [H(f"{trade} Subcontract Agreement"),
         P(f"This Agreement is made between Harbor Point Constructors LLC (the Contractor) and {sub} (the "
           f"Subcontractor) for {trade.lower()} work at the Harbor Point Office Tower, Kansas City, Missouri."),
         S("Article 1: Scope of Work"),
         P(f"1.1 The Subcontractor shall furnish all labor, materials and equipment for the {trade.lower()} work "
           "described in the project specifications."),
         S("Article 2: Contract Sum"), P(f"2.1 The Contract Sum is {sum_}, subject to written change orders.")],
        [S("Article 3: Payment"),
         P("3.1 The Subcontractor shall submit a pay application on the 20th day of each month."),
         P("3.2 The Contractor shall pay the Subcontractor within 45 days after the Owner approves the pay application."),
         P(f"3.3 Retainage. The Contractor shall withhold {r1} of each payment until the work is {pct} complete, "
           f"and {r2} of each payment after that point.")],
        [S("Article 4: Time and Delays"),
         P(f"4.1 The Subcontractor shall begin work within {notice} days of written notice to proceed."),
         P(f"4.2 Liquidated Damages. If the Subcontractor fails to complete the work on time, the Subcontractor "
           f"shall pay the Contractor {ld} for each calendar day of delay."),
         S("Article 5: Changes"),
         P("5.1 No change is valid unless authorized in writing before the changed work begins.")],
        [S("Article 6: Insurance"),
         P(f"6.1 The Subcontractor shall carry commercial general liability insurance of not less than {cgl} per occurrence."),
         S("Article 7: Termination"),
         P(f"7.1 The Contractor may terminate for cause if the Subcontractor fails to correct a default within {cure} days after written notice.")],
    ])


ELECTRICAL_SUB = make_sub("Electrical", "Lakeside Electric LLC", "$1,215,000", "8 percent", "4 percent", "40 percent", "$1,200", "$3,000,000", 10, 14)
DRYWALL_SUB = make_sub("Drywall", "Summit Interiors LLC", "$368,200", "7 percent", "3 percent", "60 percent", "$400", "$1,000,000", 3, 10)
HVAC_SUB = make_sub("HVAC", "Midwest Climate Systems LLC", "$894,000", "9 percent", "4 percent", "50 percent", "$1,000", "$2,000,000", 7, 5)

CRANE_PLAN = dict(file="crane_and_rigging_plan.pdf", title="Crane and Rigging Plan", pages=[
    [H("Crane and Rigging Plan"),
     S("1. Scope"), P("1.1 This plan covers the tower crane and mobile crane lifts at the Harbor Point Office Tower."),
     S("2. Lift Planning"),
     P("2.1 A critical lift plan is required for any lift over 75 percent of the crane rated capacity."),
     P("2.2 The crane operator shall stop lifting when sustained wind speed exceeds 25 miles per hour.")],
    [S("3. Crew Requirements"),
     P("3.1 Riggers shall wear a hard hat, gloves and safety glasses during all lifts."),
     P("3.2 Only the designated signal person may direct the crane operator."),
     P("3.3 No worker shall stand under a suspended load."),
     S("4. Inspection"), P("4.1 The crane shall be inspected by a qualified person before each shift and after any high wind event.")],
])
EXCAVATION_PLAN = dict(file="excavation_safety_plan.pdf", title="Excavation Safety Plan", pages=[
    [H("Excavation Safety Plan"),
     S("1. Scope"), P("1.1 This plan covers trenching and excavation for footings and utilities."),
     S("2. Protective Systems"),
     P("2.1 A protective system is required for any trench 5 feet or deeper."),
     P("2.2 Spoil piles shall be kept at least 2 feet from the edge of the excavation.")],
    [S("3. Access"), P("3.1 A ladder shall be provided within 25 feet of workers in any trench 4 feet or deeper."),
     S("4. Inspection"), P("4.1 The competent person shall inspect each excavation daily and after every rainstorm.")],
])


def minutes(date_label, items, schedule, open_items):
    return dict(file=f"weekly_meeting_minutes_{date_label[1]}.pdf", title="Weekly Coordination Meeting Minutes", pages=[
        [H(f"Weekly Coordination Meeting Minutes: {date_label[0]}"),
         P("Attendees: project manager, superintendent, Site Safety Officer, structural engineer, electrical foreman."),
         S("Safety"), P(items),
         S("Schedule"), P(schedule)],
        [S("Open Items"), P(open_items)],
    ])


MINUTES_EXTRA = [
    minutes(("March 5, 2026", "2026-03-05"), "Housekeeping in the laydown yard needs improvement before the next inspection.",
            "The Level 2 slab pour is planned for Monday, March 9. Rebar delivery for Level 2 is confirmed for Thursday, March 5.",
            "RFI-014 slab penetration at gridline C-4 is open. The structural engineer will respond next week."),
    minutes(("March 19, 2026", "2026-03-19"), "One minor first-aid incident this week. A written report was filed.",
            "The Level 3 slab pour was completed on schedule. The curing plan is in effect. The masonry mock-up panel is ahead of schedule.",
            "Curtain wall shop drawings are late. The supplier will confirm a new date by Monday."),
    minutes(("March 26, 2026", "2026-03-26"), "A scaffold tag was found missing on the south elevation and was replaced the same day.",
            "The Level 4 slab pour is planned for Monday, April 6. Roof drain submittal is due April 20.",
            "RFI-019 was rejected. The contractor will proceed with bars as scheduled."),
]

# --- insurance filler
IA_ENDORSEMENT = dict(file="IA210_iowa_water_backup_endorsement.pdf", title="Iowa Endorsement IA-210", pages=[
    [H("Iowa Endorsement IA-210: Water Backup Coverage"),
     P("This endorsement modifies Homeowners Policy Form HO-3 (Edition 01/2023) for policies issued in Iowa."),
     P("1. Section I Exclusion 4.2(b) is amended. We cover direct loss caused by water or sewage that backs up "
       "through sewers or drains, up to $5,000 for each occurrence. Overflow from a sump pump is not covered."),
     P("2. All other exclusions in Section 4.2 remain in effect.")],
    [P("3. Optional Higher Limit. You may choose a limit of $15,000 for each occurrence for an additional premium."),
     P("4. This endorsement applies only to policies issued in Iowa.")],
])
TX_ENDORSEMENT = dict(file="TX305_texas_wind_hail_endorsement.pdf", title="Texas Endorsement TX-305", pages=[
    [H("Texas Endorsement TX-305: Wind and Hail Deductible"),
     P("This endorsement modifies Homeowners Policy Form HO-3 (Edition 01/2023) for policies issued in Texas."),
     P("1. A wind and hail deductible of 1% of the Coverage A limit applies to each loss caused by windstorm or hail."),
     P("2. Deductibles for all other perils are shown in the declarations.")],
    [P("3. This endorsement applies only to policies issued in Texas.")],
])
BULLETIN_2022 = dict(file="regulatory_bulletin_2022_11.pdf", title="Insurance Department Bulletin 2022-11", pages=[
    [H("Insurance Department Bulletin 2022-11"),
     P("Subject: Payment and communication standards. This is a synthetic bulletin created for software "
       "testing and is not a real regulatory document."),
     P("1. Insurers shall pay the undisputed amount of a property claim within 30 days after receiving proof of loss."),
     P("2. Insurers shall acknowledge written communications from policyholders within 15 days.")],
])
BULLETIN_2023 = dict(file="regulatory_bulletin_2023_03.pdf", title="Insurance Department Bulletin 2023-03", pages=[
    [H("Insurance Department Bulletin 2023-03"),
     P("Subject: Appraisal procedures. This is a synthetic bulletin created for software testing and is not a "
       "real regulatory document."),
     P("1. Each party shall name an appraiser within 20 days after a written demand for appraisal."),
     P("2. The two appraisers shall select an umpire within 15 days.")],
])


def gen_procedure(rnd, file, title, topics, roles, avoid, parts=3):
    """Claims or underwriting procedure document made from clause templates."""
    verbs = ["review", "document", "forward", "record", "escalate", "verify"]
    pages = []
    k = 1
    for pi in range(parts):
        els = [H(title)] if pi == 0 else []
        for _ in range(3):
            topic, role, v = rnd.choice(topics), rnd.choice(roles), rnd.choice(verbs)
            n = pick_n(rnd, 3, 40, avoid)
            t = rnd.randrange(5)
            if t == 0:
                text = f"{k}.1 {topic.capitalize()}. The {role} shall {v} the {topic} within {n} business days."
            elif t == 1:
                text = f"{k}.1 Approval. The {role} must approve any {topic} exceeding ${pick_n(rnd, 2, 9, avoid)},500."
            elif t == 2:
                text = f"{k}.1 Records. Retain the file for each {topic} for {pick_n(rnd, 3, 9, avoid)} years after the matter is closed."
            elif t == 3:
                text = f"{k}.1 Notice. Notify the policyholder in writing within {n} days when the {topic} changes."
            else:
                text = f"{k}.1 Quality review. A {role} shall sample {n} percent of closed {topic} files each quarter."
            els.append(S(f"{k}. {topic.capitalize()}"))
            els.append(P(text))
            k += 1
        pages.append(els)
    return dict(file=file, title=title, pages=pages)


def gen_policy_form(rnd, file, title, product, avoid):
    perils = ["fire", "windstorm", "theft", "vandalism", "collision", "glass breakage"]
    pages = []
    for pi in range(5):
        els = [H(title), P(f"Prairie Mutual Insurance Company. This form describes {product} coverage.")] if pi == 0 else []
        els.append(S(f"Section {pi + 1}"))
        for j in range(1, 4):
            peril = rnd.choice(perils)
            n = pick_n(rnd, 10, 45, avoid)
            els.append(P(f"{pi + 1}.{j} We cover direct physical loss from {peril} subject to the exclusions. "
                         f"A deductible of ${pick_n(rnd, 2, 9, avoid) * 100} applies. Report the loss within {n} days."))
        pages.append(els)
    pages[-1].append(P(f"Proof of Loss. Send us a signed proof of loss within 30 days after our request."))
    return dict(file=file, title=title, pages=pages)


def build_filler(seed=7):
    rnd = random.Random(seed)
    avoid = {2, 5, 12, 21, 60, 90}
    construction = [gen_spec(rnd, n, t, nouns, std, avoid) for n, t, nouns, std in SPEC_TOPICS]
    construction += [ELECTRICAL_SUB, DRYWALL_SUB, HVAC_SUB, CRANE_PLAN, EXCAVATION_PLAN] + MINUTES_EXTRA
    claims_topics = ["subrogation recovery", "salvage sale", "total loss valuation", "contractor estimate",
                     "reserve change", "supplement request", "recorded statement", "vendor invoice"]
    uw_topics = ["new application", "renewal", "roof inspection", "coverage increase", "cancellation notice"]
    staff = ["supervisor", "team lead", "claims examiner", "underwriter", "manager"]
    insurance = [IA_ENDORSEMENT, TX_ENDORSEMENT, BULLETIN_2022, BULLETIN_2023,
                 gen_policy_form(rnd, "PA100_personal_auto_form_2023.pdf", "Personal Auto Policy Form PA-100", "personal auto", avoid),
                 gen_policy_form(rnd, "CP200_commercial_property_form_2023.pdf", "Commercial Property Form CP-200", "commercial property", avoid),
                 gen_procedure(rnd, "claims_subrogation_and_salvage.pdf", "Claims Manual: Subrogation and Salvage", claims_topics, staff, avoid),
                 gen_procedure(rnd, "claims_estimates_and_reserves.pdf", "Claims Manual: Estimates and Reserves", claims_topics, staff, avoid),
                 gen_procedure(rnd, "complaint_handling_procedure.pdf", "Complaint Handling Procedure", claims_topics, staff, avoid),
                 gen_procedure(rnd, "underwriting_guidelines.pdf", "Underwriting Guidelines", uw_topics, staff, avoid, parts=4),
                 gen_procedure(rnd, "agent_handbook.pdf", "Agent Handbook", uw_topics, staff, avoid, parts=3)]
    return construction, insurance


SCENARIOS = [CONSTRUCTION, INSURANCE]


# ---------------------------------------------------------------- rendering
def _font(size):
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def scanned_image(title, lines, seed):
    """Render text to an image that looks lightly scanned: slight tilt, blur and speckle."""
    rnd = random.Random(seed)
    width, height = 1700, 2200  # letter at 200 DPI
    img = Image.new("L", (width, height), 250)
    draw = ImageDraw.Draw(img)
    draw.text((170, 200), title, font=_font(64), fill=20)
    y = 360
    for line in lines:
        draw.text((170, y), line, font=_font(44), fill=25)
        y += 110
    for _ in range(1800):  # speckle
        x, yy = rnd.randrange(width), rnd.randrange(height)
        draw.point((x, yy), fill=rnd.randrange(150, 235))
    img = img.rotate(0.6, resample=Image.BICUBIC, fillcolor=250)
    img = img.filter(ImageFilter.GaussianBlur(0.7))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def build_pdf(doc, project, path):
    styles = getSampleStyleSheet()
    st_h = ParagraphStyle("h", parent=styles["Title"], fontSize=17, leading=21, spaceAfter=10)
    st_s = ParagraphStyle("s", parent=styles["Heading3"], fontSize=12, spaceBefore=8, spaceAfter=4)
    st_p = ParagraphStyle("p", parent=styles["BodyText"], fontSize=10.5, leading=14, spaceAfter=6)
    st_c = ParagraphStyle("c", parent=styles["BodyText"], fontSize=9, leading=11)
    scanned = set(doc.get("scanned", []))

    def footer(canvas, _doc):
        n = canvas.getPageNumber()
        if n in scanned:
            return  # scanned pages carry no text layer at all
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawString(0.75 * inch, 0.45 * inch,
                          f"Synthetic test document, not real | {project} | {doc['title']} | page {n}")
        canvas.restoreState()

    story = []
    for index, page in enumerate(doc["pages"], start=1):
        for el in page:
            kind = el[0]
            if kind == "h":
                story.append(Paragraph(el[1], st_h))
            elif kind == "s":
                story.append(Paragraph(el[1], st_s))
            elif kind == "p":
                story.append(Paragraph(el[1], st_p))
            elif kind == "t":
                header, rows, widths = el[1], el[2], el[3]
                data = [[Paragraph(f"<b>{c}</b>", st_c) for c in header]]
                data += [[Paragraph(c, st_c) for c in row] for row in rows]
                table = Table(data, colWidths=[w * inch for w in widths], repeatRows=1)
                table.setStyle(TableStyle([
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]))
                story.append(table)
                story.append(Spacer(1, 8))
            elif kind == "scan":
                buf = scanned_image(el[1], el[2], seed=f"{doc['file']}-{index}")
                story.append(RLImage(buf, width=7.0 * inch, height=7.0 * inch * 2200 / 1700))
        if index < len(doc["pages"]):
            story.append(PageBreak())

    SimpleDocTemplate(
        str(path), pagesize=letter, leftMargin=0.75 * inch, rightMargin=0.75 * inch,
        topMargin=0.75 * inch, bottomMargin=0.8 * inch, title=doc["title"], author="Synthetic corpus",
        invariant=True,  # deterministic output
    ).build(story, onFirstPage=footer, onLaterPages=footer)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-filler", action="store_true", help="only the core documents (about 20 pages each)")
    args = ap.parse_args()
    if not args.no_filler:
        extra_c, extra_i = build_filler()
        CONSTRUCTION["docs"] = CONSTRUCTION["docs"] + extra_c
        INSURANCE["docs"] = INSURANCE["docs"] + extra_i
    for scenario in SCENARIOS:
        folder = OUT / scenario["name"]
        if folder.exists():
            for old in folder.glob("*.pdf"):
                old.unlink()  # start clean so removed docs do not linger
    manifest = {}
    for scenario in SCENARIOS:
        folder = OUT / scenario["name"]
        folder.mkdir(parents=True, exist_ok=True)
        manifest[scenario["name"]] = {}
        for doc in scenario["docs"]:
            build_pdf(doc, scenario["project"], folder / doc["file"])
            manifest[scenario["name"]][doc["file"]] = {
                "pages": len(doc["pages"]),
                "scanned_pages": doc.get("scanned", []),
            }
            print(f"  {scenario['name']}/{doc['file']}: {len(doc['pages'])} pages")
        print(f"{scenario['name']}: {len(scenario['docs'])} docs, "
              f"{sum(len(d['pages']) for d in scenario['docs'])} pages")
    (OUT / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Wrote {OUT / 'MANIFEST.json'}")


if __name__ == "__main__":
    main()
