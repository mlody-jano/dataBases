"""Podgląd skanu ze znakiem wodnym: imię i nazwisko użytkownika oraz data (WF.15)."""
import io
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from ..config import settings

_FONT = "WatermarkFont"
_font_ready = False


def _ensure_font() -> None:
    # czcionka TrueType, bo standardowe czcionki PDF nie mają polskich znaków (ą, ę, ł, ń…)
    global _font_ready
    if not _font_ready:
        pdfmetrics.registerFont(TTFont(_FONT, settings.watermark_font_path))
        _font_ready = True


def _overlay(width: float, height: float, text: str):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    size = max(12, min(width, height) / 28)
    c.setFont(_FONT, size)
    c.setFillColorRGB(0.45, 0.45, 0.45)
    c.setFillAlpha(0.28)
    c.translate(width / 2, height / 2)
    c.rotate(35)
    span = int(max(width, height))
    step = int(size * 5)
    for row, y in enumerate(range(-span, span, step)):
        for x in (-span * 0.7, 0, span * 0.7):
            c.drawCentredString(x + (size * 6 if row % 2 else 0), y, text)
    c.save()
    buf.seek(0)
    return PdfReader(buf).pages[0]


def stamp_pdf(path: Path, text: str) -> bytes:
    _ensure_font()
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        reader.decrypt("")
    # pypdf >= 7: strony muszą należeć do writera, zanim zostaną z czymś połączone
    writer = PdfWriter(clone_from=reader)
    for page in writer.pages:
        box = page.mediabox
        page.merge_page(_overlay(float(box.width), float(box.height), text))
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
