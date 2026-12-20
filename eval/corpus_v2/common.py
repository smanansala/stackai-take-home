"""Shared layout helpers for the v2 corpora.

A `Doc` wraps a reportlab canvas. Text is placed with platypus flowables into column frames,
so columns, page breaks and splits across pages work like a real layout program.
Every text page gets a footer saying the document is synthetic.
"""
import io
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

W, H = letter
NOTICE = "Synthetic test document, not real"
MARGIN = 54


def style(name="b", font="Helvetica", size=10, leading=None, **kw):
    return ParagraphStyle(name, fontName=font, fontSize=size, leading=leading or size * 1.25, **kw)


class Doc:
    """One PDF. `layout(doc, page_no)` is called on each new page and returns the column frames
    [(x, top, width, height)] and draws headers and footers."""

    def __init__(self, path, layout, project):
        self.path = str(path)
        self.c = canvas.Canvas(self.path, pagesize=letter, invariant=1)
        self.layout, self.project = layout, project
        self.page = 0
        self.frames, self.col, self.y = [], 0, 0
        self.scanned, self.started = [], False

    # --- pages
    def new_page(self):
        if self.started:
            self.c.showPage()
        self.started = True
        self.page += 1
        self.frames = self.layout(self, self.page)
        self.col = 0
        self.y = self.frames[0][1] if self.frames else 0

    def footer_notice(self, y=26, size=6.5):
        self.c.setFont("Helvetica", size)
        self.c.setFillColor(colors.grey)
        self.c.drawString(MARGIN, y, f"{NOTICE} | {self.project}")
        self.c.setFillColor(colors.black)

    def blank_page(self):
        """A page with no text at all (no footer either), as in printed forms."""
        if self.started:
            self.c.showPage()
        self.started = True
        self.page += 1
        self.frames, self.y = [], 0

    def scan_page(self, image_buf):
        """A page that is only an image, with no text layer."""
        if self.started:
            self.c.showPage()
        self.started = True
        self.page += 1
        self.frames, self.y = [], 0
        from reportlab.lib.utils import ImageReader
        self.c.drawImage(ImageReader(image_buf), 0, 0, width=W, height=H)
        self.scanned.append(self.page)

    def break_page(self):
        self.new_page()

    # --- flow
    def add(self, f, gap=0):
        """Place a flowable in the current column, splitting across columns and pages."""
        if not self.started:
            self.new_page()
        while True:
            x, top, w, h = self.frames[self.col]
            bottom = top - h
            avail = self.y - bottom
            _, fh = f.wrap(w, 1e6)
            if fh <= avail:
                f.drawOn(self.c, x, self.y - fh)
                self.y -= fh + gap
                return
            parts = f.split(w, avail) if avail > 30 else []
            if len(parts) >= 2:
                first, *rest = parts
                _, fh1 = first.wrap(w, 1e6)
                first.drawOn(self.c, x, self.y - fh1)
                self.advance()
                for r in rest[:-1]:
                    self.add(r)
                f = rest[-1]
                continue
            if self.y >= top - 1:  # empty column and still too tall: draw anyway
                f.drawOn(self.c, x, self.y - fh)
                self.y -= fh + gap
                return
            self.advance()

    def manual_list(self, items, font="Helvetica", size=10, leading=13, indent=26, gap=4):
        """Labelled list drawn the way word processors export it: the label and each text line are separate
        strings, drawn one after the other, with the text starting at a fixed indent."""
        from reportlab.lib.utils import simpleSplit
        if not self.started:
            self.new_page()
        for label, text in items:
            x, top, w, h = self.frames[self.col]
            lines = simpleSplit(text, font, size, w - indent)
            if self.y - leading * len(lines) < top - h:
                self.advance()
                x, top, w, h = self.frames[self.col]
            self.c.setFont(font, size)
            self.c.drawString(x, self.y - size, label)
            for k, ln in enumerate(lines):
                self.c.drawString(x + indent, self.y - size - k * leading, ln)
            self.y -= leading * len(lines) + gap

    def advance(self):
        if self.col + 1 < len(self.frames):
            self.col += 1
            self.y = self.frames[self.col][1]
        else:
            self.new_page()

    def para(self, text, st, gap=4):
        self.add(Paragraph(text, st), gap)

    def table(self, rows, widths, st, header_bg=colors.HexColor("#d9e2f3"), grid=True, gap=6, extra=()):
        data = [[Paragraph(str(c), st) for c in r] for r in rows]
        t = Table(data, colWidths=widths, repeatRows=1)
        cmds = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, 0), header_bg),
                ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
        if grid:
            cmds.append(("GRID", (0, 0), (-1, -1), 0.5, colors.black))
        t.setStyle(TableStyle(cmds + list(extra)))
        self.add(t, gap)

    def save(self):
        self.c.save()
        return self.scanned


def one_column(margin=MARGIN, top=H - 60, bottom=48):
    return [(margin, top, W - 2 * margin, top - bottom)]


def columns(n, margin=MARGIN, top=H - 60, bottom=48, gutter=18):
    w = (W - 2 * margin - gutter * (n - 1)) / n
    return [(margin + i * (w + gutter), top, w, top - bottom) for i in range(n)]


# --- scanned pages
def _font(size):
    from PIL import ImageFont
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def scan_image(title, lines, seed, tilt=1.1, boxes=True):
    """A lightly degraded page image: tilt, blur, speckle, a dark edge and optional ruled boxes."""
    rnd = random.Random(seed)
    w, h = 1700, 2200
    img = Image.new("L", (w, h), 246)
    d = ImageDraw.Draw(img)
    d.text((170, 190), title, font=_font(62), fill=25)
    y = 330
    for ln in lines:
        if boxes and ln.startswith("[ ]"):
            d.rectangle((170, y + 6, 214, y + 50), outline=30, width=4)
            ln = ln[3:].strip()
            d.text((250, y), ln, font=_font(44), fill=25)
        else:
            d.text((170, y), ln, font=_font(44), fill=25)
        y += 105
    for _ in range(2600):
        d.point((rnd.randrange(w), rnd.randrange(h)), fill=rnd.randrange(120, 230))
    d.rectangle((0, 0, 22, h), fill=190)
    img = img.rotate(tilt, resample=Image.BICUBIC, fillcolor=246).filter(ImageFilter.GaussianBlur(0.8))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def fonts():
    """Register a monospaced face with a bold, used for the guide specification."""
    base = "/usr/share/fonts/truetype/liberation2/"
    if not Path(base).exists():
        base = "/usr/share/fonts/truetype/liberation/"
    try:
        pdfmetrics.registerFont(TTFont("Mono", base + "LiberationMono-Regular.ttf"))
        pdfmetrics.registerFont(TTFont("Mono-Bold", base + "LiberationMono-Bold.ttf"))
        return "Mono", "Mono-Bold"
    except Exception:  # noqa: BLE001
        return "Courier", "Courier-Bold"
