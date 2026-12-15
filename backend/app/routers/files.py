"""Skany: podgląd (WF.15) i pobranie oryginału (WF.16).
Znak wodny i blokada pobierania (WB.10) mają priorytet C i nie są jeszcze zrobione."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app.db import get_conn, run
from app.errors import responses
from app.security import ADMIN, ARCHIWISTA, STAFF_ROLES, get_current_user, require_role
from app.services import files

router = APIRouter(prefix="/files", tags=["Skany"])


def _scan(conn, user: dict, document_id: UUID):
    """Ścieżka skanu, jeśli użytkownik ma do niego dostęp: rola z pełnym dostępem
    albo zatwierdzone wypożyczenie cyfrowe przed terminem zwrotu."""
    row = run(conn, "file_get_scan", document_id=document_id).fetchone()
    if row is None:
        raise HTTPException(404, "Dokument nie ma skanu")
    # pracownik i kierownik (także z innego wydziału) czytają skan tylko w ramach wypożyczenia cyfrowego (T4, T5)
    if user["role"] not in STAFF_ROLES and run(
            conn, "loan_digital_access", document_id=document_id, user_id=user["id"]).fetchone() is None:
        raise HTTPException(403, "Brak aktywnego wypożyczenia cyfrowego tego dokumentu")
    try:
        path = files.resolve(row["file_path"])
    except ValueError:
        raise HTTPException(500, "Nieprawidłowa ścieżka pliku")
    if not path.exists():
        raise HTTPException(404, "Plik skanu nie istnieje na dysku")
    return path, row["barcode"]


@router.get("/{document_id}/preview", summary="Podgląd skanu w przeglądarce (WF.15)",
            response_class=FileResponse, responses=responses(401, 403, 404))
def preview_scan(document_id: UUID, user: dict = Depends(get_current_user), conn=Depends(get_conn)):
    path, barcode = _scan(conn, user, document_id)
    return FileResponse(path, media_type="application/pdf", filename=f"{barcode}.pdf",
                        content_disposition_type="inline", headers={"Cache-Control": "no-store"})


@router.get("/{document_id}/download", summary="Pobranie oryginału skanu (WF.16)",
            response_class=FileResponse, responses=responses(401, 403, 404))
def download_scan(document_id: UUID, user: dict = Depends(require_role(ARCHIWISTA, ADMIN)),
                  conn=Depends(get_conn)):
    path, barcode = _scan(conn, user, document_id)
    return FileResponse(path, media_type="application/pdf", filename=f"{barcode}.pdf")
