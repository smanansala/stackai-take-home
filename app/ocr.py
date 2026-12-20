"""OCR for pages with no text layer (D10, D35). Tesseract through pytesseract."""
from __future__ import annotations

import io
import math
from dataclasses import dataclass

import pymupdf

from .settings import Settings

DPI = 300
DIGIT_HEIGHT = 48


class OCRUnavailable(Exception):
    """Tesseract or its Python wrapper is not installed."""


@dataclass
class OcrResult:
    text: str
    confidence: float  # mean word confidence, 0 to 100


def read_image(png: bytes) -> OcrResult:
    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise OCRUnavailable(str(exc)) from exc
    image = Image.open(io.BytesIO(png))
    try:
        text = pytesseract.image_to_string(image)
        data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractNotFoundError as exc:
        raise OCRUnavailable("the tesseract program is not installed") from exc
    scores = [float(c) for c, w in zip(data["conf"], data["text"]) if str(w).strip() and float(c) >= 0]
    return OcrResult(text.strip(), sum(scores) / len(scores) if scores else 0.0)


def render_dpi(width: float, height: float, settings: Settings) -> int:
    """300 DPI, lowered for very large pages so that one page cannot take minutes or exhaust memory (D45)."""
    square_inches = max(width * height / (72 * 72), 1e-6)
    return max(1, min(DPI, int(math.sqrt(settings.ocr_max_pixels / square_inches))))


def read_pages(source: bytes, numbers: list[int], settings: Settings) -> dict[int, OcrResult]:
    """OCR the given 1-based pages of a PDF. Raises OCRUnavailable if Tesseract is missing."""
    out: dict[int, OcrResult] = {}
    if not numbers:
        return out
    with pymupdf.open(stream=source, filetype="pdf") as pdf:
        for n in numbers:
            page = pdf[n - 1]
            png = page.get_pixmap(dpi=render_dpi(page.rect.width, page.rect.height, settings)).tobytes("png")
            out[n] = read_image(png)
    return out


def read_digits(png: bytes) -> str:
    """The digits in a tiny picture, or "" (D48)."""
    try:
        import pytesseract
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise OCRUnavailable(str(exc)) from exc
    image = Image.open(io.BytesIO(png)).convert("L")
    # Tesseract reads a lone digit best about 48 pixels high with a white border around it
    image = image.resize((max(1, image.width * DIGIT_HEIGHT // image.height), DIGIT_HEIGHT), Image.LANCZOS)
    image = ImageOps.expand(image, 40, 255)
    try:
        text = pytesseract.image_to_string(image, config="--psm 7 -c tessedit_char_whitelist=0123456789")
    except pytesseract.TesseractNotFoundError as exc:
        raise OCRUnavailable("the tesseract program is not installed") from exc
    text = text.strip()
    return text if text.isdigit() else ""


def paragraphs(text: str) -> list[str]:
    """Split OCR text on blank lines; lines inside a paragraph are joined with a space."""
    blocks = [" ".join(b.split()) for b in text.replace("\r", "").split("\n\n")]
    return [b for b in blocks if b]
