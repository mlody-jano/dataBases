"""Obraz kodu kreskowego (Code 128, SVG) gotowy do wydruku na etykiecie (WF.06)."""
import io

from barcode import Code128
from barcode.writer import SVGWriter


def barcode_svg(code: str) -> bytes:
    buf = io.BytesIO()
    Code128(code, writer=SVGWriter()).write(buf, options={"write_text": True, "module_height": 12.0})
    return buf.getvalue()
