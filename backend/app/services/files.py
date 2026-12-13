"""Pliki skanów na dysku. W bazie (document_files.file_path) trzymamy ścieżkę względną."""
import logging
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, UploadFile

from ..config import settings

log = logging.getLogger(__name__)
_CHUNK = 1024 * 1024


def resolve(relative_path: str) -> Path:
    base = settings.upload_dir.resolve()
    path = (base / relative_path).resolve()
    if base not in path.parents:
        raise ValueError("Ścieżka poza katalogiem skanów")
    return path


def save_upload(upload: UploadFile, document_id: UUID) -> str:
    """Zapisuje skan jako <document_id>.pdf (nazwa pliku od użytkownika nigdy nie trafia na dysk).
    Wymusza format PDF (WF.03) i limit rozmiaru (WNF.02)."""
    relative = f"{document_id}.pdf"
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    path = resolve(relative)
    limit = settings.max_upload_mb * 1024 * 1024
    size = 0
    try:
        with open(path, "wb") as out:
            while chunk := upload.file.read(_CHUNK):
                if size == 0 and not chunk.startswith(b"%PDF-"):
                    raise HTTPException(422, "Skan musi być plikiem PDF")
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"Skan przekracza limit {settings.max_upload_mb} MB")
                out.write(chunk)
        if size == 0:
            raise HTTPException(422, "Plik skanu jest pusty")
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return relative


def remove(relative_path: str) -> None:
    try:
        resolve(relative_path).unlink(missing_ok=True)
    except (OSError, ValueError):
        log.exception("Nie udało się usunąć pliku skanu %s", relative_path)
