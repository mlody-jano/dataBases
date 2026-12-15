"""Dokumenty: T1, T11, T12, wyszukanie po kodzie (WNF.05), edycja (WF.04),
przeniesienie (WF.09), podgląd zapisywany w dzienniku (WF.23)."""
from datetime import date
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile

from app.db import client_ip, get_conn, run, transaction
from app.errors import responses
from app.schemas.common import DocumentStatus
from app.schemas.documents import DocumentUpdate, MoveDocument
from app.security import (
    ADMIN, ARCHIWISTA, KIEROWNIK, PRACOWNIK,
    can_see_department, get_current_user, require_role,
)
from app.services import files
from app.services.barcodes import barcode_svg

router = APIRouter(prefix="/documents", tags=["Dokumenty"])


def _get_visible(conn, user: dict, document_id: UUID) -> dict:
    """szczegóły dokumentu albo 404, gdy dokument należy do innego wydziału
    (404 zamiast 403, żeby nie pokazać, że taki dokument istnieje)."""
    row = run(conn, "doc_get_details", document_id=document_id).fetchone()
    if row is None or not can_see_department(user, row["department_id"]):
        raise HTTPException(404, "Nie znaleziono dokumentu")
    return row


@router.post("", status_code=201, summary="T1. Rejestracja dokumentu",
             responses=responses(401, 403, 413, 422))
def register_document(
    request: Request,
    jrwa_category_id: Annotated[UUID, Form()],
    reference_number: Annotated[str, Form(min_length=1, max_length=100)],
    title: Annotated[str, Form(min_length=1, max_length=255)],
    date_from: Annotated[date, Form()],
    sender: Annotated[str | None, Form(max_length=255)] = None,
    recipient: Annotated[str | None, Form(max_length=255)] = None,
    date_to: Annotated[date | None, Form()] = None,
    closed_at: Annotated[date | None, Form()] = None,
    file: Annotated[UploadFile | None, File(description="Skan PDF, najwyżej 50 MB (WNF.02)")] = None,
    user: dict = Depends(require_role(PRACOWNIK, KIEROWNIK)),
    conn=Depends(get_conn),
):
    """T1 (WB.1, WB.2, WB.3). Dokument dostaje kod DOK-RRRR-NNNNNN i status W_PRZYGOTOWANIU,
    wydział bierzemy z konta zalogowanego użytkownika.

    Skan zapisujemy na dysk **przed** transakcją; jeśli transakcja się nie uda, plik jest usuwany."""
    document_id = uuid4()
    saved = files.save_upload(file, document_id) if file is not None and file.filename else None
    try:
        with transaction(conn, user["id"], client_ip(request)):
            row = run(conn, "t1_insert_document",
                      document_id=document_id, jrwa_category_id=jrwa_category_id,
                      department_id=user["department_id"], user_id=user["id"],
                      reference_number=reference_number, title=title, sender=sender, recipient=recipient,
                      date_from=date_from, date_to=date_to, closed_at=closed_at, metadata=None).fetchone()
            if saved:
                # OCR (WB.18, priorytet C) jeszcze nie jest zrobiony: tekst skanu zostaje pusty
                run(conn, "t1_insert_file", file_id=uuid4(), document_id=document_id,
                    file_path=saved, ocr_text=None)
    except BaseException:
        if saved:
            files.remove(saved)
        raise
    return {"id": row["id"], "barcode": row["barcode"], "status": "W_PRZYGOTOWANIU", "has_file": bool(saved)}


@router.get("", summary="T11. Wyszukiwanie dokumentów z kontrolą dostępu", responses=responses(401, 422))
def search_documents(
    status: DocumentStatus | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    department_id: UUID | None = None,
    jrwa_category_id: UUID | None = None,
    phrase: Annotated[str | None, Query(min_length=1, description="Fraza w tytule albo w tekście OCR")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    user: dict = Depends(get_current_user),
    conn=Depends(get_conn),
):
    """T11 (WB.14, WF.27). Archiwista, komisja i administrator widzą wszystkie dokumenty,
    pracownik i kierownik tylko dokumenty swojego wydziału (warunek w samym zapytaniu)."""
    return run(conn, "t11_search_documents",
               user_id=user["id"], status=status, date_from=date_from, date_to=date_to,
               department_id=department_id, jrwa_category_id=jrwa_category_id,
               phrase=phrase, limit=limit, offset=offset).fetchall()


@router.get("/by-barcode/{barcode}", summary="Wyszukanie dokumentu po kodzie kreskowym (WNF.05)",
            responses=responses(401, 404))
def get_by_barcode(barcode: str, user: dict = Depends(get_current_user), conn=Depends(get_conn)):
    """WNF.05: odczyt po zeskanowaniu kodu DOK-RRRR-NNNNNN (indeks UNIQUE na documents.barcode)."""
    row = run(conn, "doc_get_by_barcode", barcode=barcode).fetchone()
    if row is None or not can_see_department(user, row["department_id"]):
        raise HTTPException(404, "Nie znaleziono dokumentu")
    return row


@router.get("/{document_id}", summary="Szczegóły dokumentu (odczyt zapisywany w dzienniku, WF.23)",
            responses=responses(401, 404))
def document_details(document_id: UUID, request: Request,
                     user: dict = Depends(get_current_user), conn=Depends(get_conn)):
    """WF.23: każde otwarcie szczegółów dopisuje do audit_logs wpis VIEW
    (trigger fn_audit widzi tylko zmiany, więc odczyt zapisuje backend)."""
    with transaction(conn, user["id"], client_ip(request)):
        row = _get_visible(conn, user, document_id)
        run(conn, "wf23_log_document_view", user_id=user["id"], document_id=document_id,
            ip_address=client_ip(request))
    return row


@router.put("/{document_id}", summary="Edycja metadanych dokumentu (WF.04)", responses=responses(401, 403, 404, 409, 422))
def update_document(document_id: UUID, body: DocumentUpdate, request: Request,
                    user: dict = Depends(require_role(PRACOWNIK, KIEROWNIK, ARCHIWISTA, ADMIN)),
                    conn=Depends(get_conn)):
    """WF.04. Pełna podmiana pól opisowych. Pracownik i kierownik edytują tylko dokumenty
    swojego wydziału. Dokumentu zniszczonego (po T8) nie można zmienić."""
    with transaction(conn, user["id"], client_ip(request)):
        row = run(conn, "doc_get_details", document_id=document_id).fetchone()
        if row is None or (user["role"] in (PRACOWNIK, KIEROWNIK) and user["department_id"] != row["department_id"]):
            raise HTTPException(404, "Nie znaleziono dokumentu")
        if run(conn, "wf04_update_document", document_id=document_id, **body.model_dump()).fetchone() is None:
            raise HTTPException(409, "Dokumentu zniszczonego nie można edytować")
        return run(conn, "doc_get_details", document_id=document_id).fetchone()


@router.post("/{document_id}/move", summary="Przeniesienie dokumentu do innego pudła (WF.09)",
             responses=responses(401, 403, 409, 422))
def move_document(document_id: UUID, body: MoveDocument, request: Request,
                  user: dict = Depends(require_role(ARCHIWISTA)), conn=Depends(get_conn)):
    """WF.09: procedura sp_move_document sama sprawdza rolę, pudło i status dokumentu."""
    with transaction(conn, user["id"], client_ip(request)):
        run(conn, "wf09_move_document", document_id=document_id, archivist_id=user["id"],
            location_id=body.location_id)
    return {"id": document_id, "storage_location_id": body.location_id}


@router.get("/{document_id}/history", summary="T12. Historia obiegu dokumentu", responses=responses(401, 403))
def document_history(document_id: UUID, user: dict = Depends(require_role(ADMIN)), conn=Depends(get_conn)):
    """T12 (WB.15): wpisy z audit_logs dla dokumentu i rekordów z nim powiązanych
    (skan, pozycje protokołów, wypożyczenia)."""
    if not run(conn, "doc_exists", document_id=document_id).fetchone()["exists"]:
        raise HTTPException(404, "Nie znaleziono dokumentu")
    return run(conn, "t12_document_history", document_id=document_id).fetchall()


@router.get("/{document_id}/barcode", summary="Kod kreskowy dokumentu jako SVG do etykiety (WF.06)",
            response_class=Response, responses=responses(401, 404))
def document_barcode(document_id: UUID, user: dict = Depends(get_current_user), conn=Depends(get_conn)):
    row = _get_visible(conn, user, document_id)
    return Response(barcode_svg(row["barcode"]), media_type="image/svg+xml")
