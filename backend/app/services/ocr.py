"""Tekst skanu do wyszukiwania pełnotekstowego (WB.18). Wykonywany synchronicznie, przed zapisem T1."""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from pypdf import PdfReader

from ..config import settings

_MIN_CHARS_PER_PAGE = 20


class OcrUnavailable(Exception):
    """Brak ocrmypdf / tesseract w środowisku."""


class OcrFailed(Exception):
    """Nie udało się odczytać pliku."""


class OcrTimeout(Exception):
    pass


def _clean(text: str) -> str:
    text = text.replace("\x00", "").replace("\f", "\n")
    return re.sub(r"[ \t]+\n", "\n", text).strip()


def _text_layer(pdf_path: Path) -> list[str]:
    try:
        reader = PdfReader(str(pdf_path))
        if reader.is_encrypted:
            reader.decrypt("")
        return [(page.extract_text() or "") for page in reader.pages]
    except Exception:
        return []


def _run_ocrmypdf(pdf_path: Path) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        out_pdf, sidecar = Path(tmp) / "out.pdf", Path(tmp) / "text.txt"
        cmd = [
            sys.executable, "-m", "ocrmypdf", "--force-ocr", "--output-type", "pdf",
            "-l", settings.ocr_language, "--sidecar", str(sidecar), str(pdf_path), str(out_pdf),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=settings.ocr_timeout_seconds)
        except subprocess.TimeoutExpired:
            raise OcrTimeout()
        if proc.returncode != 0:
            if "tesseract" in proc.stderr.lower() and "not" in proc.stderr.lower() and "found" in proc.stderr.lower():
                raise OcrUnavailable(proc.stderr.strip()[-300:])
            raise OcrFailed(proc.stderr.strip()[-300:])
        return _clean(sidecar.read_text(encoding="utf-8", errors="replace")) if sidecar.exists() else ""


def extract_text(pdf_path: Path) -> str:
    """Jeśli każda strona ma warstwę tekstową, bierzemy ją. W przeciwnym razie OCR całego pliku."""
    pages = _text_layer(pdf_path)
    if pages and all(len(p.strip()) >= _MIN_CHARS_PER_PAGE for p in pages):
        return _clean("\n".join(pages))
    return _run_ocrmypdf(pdf_path)
