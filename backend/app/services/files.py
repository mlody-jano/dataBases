"""Pliki skanów na dysku (wolumen uploads). W bazie (document_files.file_path) jest ścieżka względna."""
import logging
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, UploadFile

from app.config import MAX_UPLOAD_MB, UPLOAD_DIR

log = logging.getLogger(__name__)
_CHUNK = 1024 * 1024
_BASE = Path(UPLOAD_DIR)


def resolve(relative_path: str) -> Path:
    """Pełna ścieżka pliku; odrzuca ścieżki wychodzące poza katalog skanów (np. ../../etc/passwd)."""
    base = _BASE.resolve()
    path = (base / relative_path).resolve()
    if base not in path.parents:
        raise ValueError("Ścieżka poza katalogiem skanów")
    return path


def save_upload(upload: UploadFile, document_id: UUID) -> str:
    """Zapisuje skan jako <document_id>.pdf (nazwa od użytkownika nie trafia na dysk).
    Sprawdza format PDF (WF.03) i limit rozmiaru (WNF.02). Zwraca ścieżkę względną."""
    relative = f"{document_id}.pdf"
    _BASE.mkdir(parents=True, exist_ok=True)
    path = resolve(relative)
    limit = MAX_UPLOAD_MB * 1024 * 1024
    size = 0
    try:
        with open(path, "wb") as out:
            while chunk := upload.file.read(_CHUNK):
                # każdy PDF zaczyna się od "%PDF-"; samo rozszerzenie .pdf niczego nie gwarantuje
                if size == 0 and not chunk.startswith(b"%PDF-"):
                    raise HTTPException(422, "Skan musi być plikiem PDF")
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"Skan przekracza limit {MAX_UPLOAD_MB} MB")
                out.write(chunk)
        if size == 0:
            raise HTTPException(422, "Plik skanu jest pusty")
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return relative


def remove(relative_path: str) -> None:
    """Usuwa plik; błąd tylko zapisuje w logu (rekord w bazie jest już zmieniony)."""
    try:
        resolve(relative_path).unlink(missing_ok=True)
    except (OSError, ValueError):
        log.exception("Nie udało się usunąć pliku skanu %s", relative_path)
