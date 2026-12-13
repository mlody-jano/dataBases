from datetime import date
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from psycopg import sql

from .. import db
from ..schemas import DocumentStatus, DocumentUpdate, MoveDocument
from ..security import (
    ADMIN, ARCHIWISTA, DEPARTMENT_ROLES, KIEROWNIK, PRACOWNIK, STAFF_ROLES,
    CurrentUser, get_current_user, require_roles,
)
from ..services import files, ocr, watermark
from ..services.barcodes import barcode_svg

router = APIRouter(prefix="/documents", tags=["documents"])


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _visible(user: CurrentUser, department_id: UUID) -> bool:
    """Kontrola dostępu z T11 (WB.14): archiwista, komisja i administrator widzą wszystko,
    pozostali tylko dokumenty swojego wydziału."""
    return user.role in STAFF_ROLES or user.department_id == department_id


# ---------------------------------------------------------------- T1 rejestracja
T1_INSERT_DOCUMENT = """
INSERT INTO documents (id, jrwa_category_id, department_id, created_by, barcode,
                       reference_number, title, sender, recipient,
                       date_from, date_to, closed_at, status)
VALUES (%(document_id)s, %(jrwa_category_id)s, %(department_id)s, %(user_id)s,
        'DOK-' || to_char(CURRENT_DATE, 'YYYY') || '-'
        || lpad(nextval('document_barcode_seq')::text, 6, '0'),
        %(reference_number)s, %(title)s, %(sender)s, %(recipient)s,
        %(date_from)s, %(date_to)s, %(closed_at)s, 'W_PRZYGOTOWANIU')
RETURNING barcode
"""
T1_INSERT_FILE = """
INSERT INTO document_files (id, document_id, file_path, mime_type, ocr_text)
VALUES (%(file_id)s, %(document_id)s, %(file_path)s, 'application/pdf', %(ocr_text)s)
"""


@router.post("", status_code=201, summary="T1. Rejestracja nowego dokumentu (opcjonalnie ze skanem PDF)")
def register_document(
    request: Request,
    jrwa_category_id: UUID = Form(...),
    reference_number: str = Form(..., min_length=1, max_length=100),
    title: str = Form(..., min_length=1, max_length=255),
    date_from: date = Form(...),
    sender: str | None = Form(None, max_length=255),
    recipient: str | None = Form(None, max_length=255),
    date_to: date | None = Form(None),
    closed_at: date | None = Form(None),
    file: UploadFile | None = File(None),
    user: CurrentUser = Depends(require_roles(PRACOWNIK, KIEROWNIK, ADMIN)),
):
    document_id, file_id = uuid4(), uuid4()
    saved = files.save_upload(file, document_id) if file is not None and file.filename else None
    try:
        ocr_text = None
        if saved:
            try:
                ocr_text = ocr.extract_text(files.resolve(saved))
            except ocr.OcrTimeout:
                raise HTTPException(504, "Rozpoznawanie tekstu (OCR) przekroczyło limit czasu")
            except ocr.OcrUnavailable as e:
                raise HTTPException(503, f"OCR jest niedostępny w tym środowisku: {e}")
            except ocr.OcrFailed as e:
                raise HTTPException(422, f"Nie udało się odczytać pliku PDF: {e}")
        with db.transaction(user.id, _ip(request)) as cur:
            row = cur.execute(
                T1_INSERT_DOCUMENT,
                dict(document_id=document_id, jrwa_category_id=jrwa_category_id, department_id=user.department_id,
                     user_id=user.id, reference_number=reference_number, title=title, sender=sender,
                     recipient=recipient, date_from=date_from, date_to=date_to, closed_at=closed_at),
            ).fetchone()
            if saved:
                cur.execute(T1_INSERT_FILE, dict(file_id=file_id, document_id=document_id, file_path=saved, ocr_text=ocr_text))
    except BaseException:
        if saved:
            files.remove(saved)
        raise
    return {"id": document_id, "barcode": row["barcode"], "has_file": bool(saved)}


# ---------------------------------------------------------------- T11 wyszukiwanie
T11_SEARCH = """
SELECT d.id, d.barcode, d.reference_number, d.title, d.status, d.date_from,
       j.symbol AS jrwa_symbol, dep.code AS department
FROM documents d
JOIN jrwa_categories j ON j.id = d.jrwa_category_id
JOIN departments dep ON dep.id = d.department_id
JOIN users u ON u.id = %(user_id)s
LEFT JOIN document_files f ON f.document_id = d.id
WHERE (u.role IN ('ARCHIWISTA', 'KOMISJA', 'ADMIN') OR d.department_id = u.department_id)
  AND (CAST(%(status)s AS varchar) IS NULL OR d.status = %(status)s)
  AND (CAST(%(date_from)s AS date) IS NULL OR d.date_from >= %(date_from)s)
  AND (CAST(%(date_to)s AS date) IS NULL OR d.date_from <= %(date_to)s)
  AND (CAST(%(department_id)s AS uuid) IS NULL OR d.department_id = %(department_id)s)
  AND (CAST(%(jrwa_category_id)s AS uuid) IS NULL OR d.jrwa_category_id = %(jrwa_category_id)s)
  AND (CAST(%(phrase)s AS text) IS NULL
       OR d.title ILIKE '%%' || %(phrase)s || '%%'
       OR to_tsvector('simple', coalesce(f.ocr_text, ''))
          @@ plainto_tsquery('simple', %(phrase)s))
ORDER BY d.date_from DESC, d.id
LIMIT %(limit)s OFFSET %(offset)s
"""


@router.get("", summary="T11. Wyszukiwanie dokumentów (metadane + pełny tekst OCR, z kontrolą dostępu)")
def search_documents(
    status: DocumentStatus | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    department_id: UUID | None = None,
    jrwa_category_id: UUID | None = None,
    phrase: str | None = Query(None, min_length=1),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(get_current_user),
):
    return db.query_all(
        T11_SEARCH,
        dict(user_id=user.id, status=status, date_from=date_from, date_to=date_to, department_id=department_id,
             jrwa_category_id=jrwa_category_id, phrase=phrase, limit=limit, offset=offset),
    )


# ---------------------------------------------------------------- szczegóły + log VIEW (WF.23)
DETAILS = """
SELECT d.id, d.barcode, d.reference_number, d.title, d.sender, d.recipient,
       d.date_from, d.date_to, d.closed_at, d.status, d.metadata,
       d.department_id, dep.code AS department,
       d.jrwa_category_id, j.symbol AS jrwa_symbol, j.name AS jrwa_name,
       d.storage_location_id, sl.name AS location_name, sl.barcode AS location_barcode,
       d.created_by, d.created_at, d.updated_at,
       EXISTS (SELECT 1 FROM document_files f WHERE f.document_id = d.id) AS has_file,
       CASE WHEN d.closed_at IS NOT NULL AND j.retention_years IS NOT NULL
            THEN make_date(EXTRACT(YEAR FROM d.closed_at)::int + 1 + j.retention_years, 1, 1)
       END AS disposal_date
FROM documents d
JOIN jrwa_categories j ON j.id = d.jrwa_category_id
JOIN departments dep ON dep.id = d.department_id
LEFT JOIN storage_locations sl ON sl.id = d.storage_location_id
WHERE d.id = %s
"""


@router.get("/{document_id}", summary="Szczegóły dokumentu (zapisywane w dzienniku jako VIEW)")
def document_details(document_id: UUID, request: Request, user: CurrentUser = Depends(get_current_user)):
    with db.transaction(user.id, _ip(request)) as cur:
        row = cur.execute(DETAILS, (document_id,)).fetchone()
        if row is None or not _visible(user, row["department_id"]):
            raise HTTPException(404, "Nie znaleziono dokumentu")
        cur.execute(
            "INSERT INTO audit_logs (user_id, action, table_name, record_id, ip_address) "
            "VALUES (%s, 'VIEW', 'documents', %s, NULLIF(%s, '')::inet)",
            (user.id, document_id, db.clean_ip(_ip(request))),
        )
    return row


# ---------------------------------------------------------------- edycja metadanych (WF.04)
@router.patch("/{document_id}", summary="Edycja metadanych dokumentu")
def update_document(
    document_id: UUID, body: DocumentUpdate, request: Request,
    user: CurrentUser = Depends(require_roles(PRACOWNIK, KIEROWNIK, ARCHIWISTA, ADMIN)),
):
    data = body.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(422, "Nie podano żadnego pola do zmiany")
    for required in ("title", "reference_number", "date_from"):
        if required in data and data[required] is None:
            raise HTTPException(422, f"Pole {required} nie może być puste")
    with db.transaction(user.id, _ip(request)) as cur:
        row = cur.execute("SELECT department_id, status FROM documents WHERE id = %s", (document_id,)).fetchone()
        if row is None or (user.role in DEPARTMENT_ROLES and user.department_id != row["department_id"]):
            raise HTTPException(404, "Nie znaleziono dokumentu")
        if row["status"] == "ZNISZCZONY":
            raise HTTPException(409, "Dokumentu zniszczonego nie można edytować")
        assignments = sql.SQL(", ").join(sql.SQL("{} = {}").format(sql.Identifier(k), sql.Placeholder(k)) for k in data)
        cur.execute(
            sql.SQL("UPDATE documents SET {} WHERE id = %(__id)s").format(assignments), {**data, "__id": document_id}
        )
    return db.query_one(DETAILS, (document_id,))


# ---------------------------------------------------------------- WF.09 przeniesienie
@router.post("/{document_id}/move", summary="Przeniesienie dokumentu do innego pudła (sp_move_document)")
def move_document(
    document_id: UUID, body: MoveDocument, request: Request,
    user: CurrentUser = Depends(require_roles(ARCHIWISTA, ADMIN)),
):
    with db.transaction(user.id, _ip(request)) as cur:
        cur.execute("CALL sp_move_document(%s, %s, %s)", (document_id, user.id, body.location_id))
    return {"id": document_id, "storage_location_id": body.location_id}


# ---------------------------------------------------------------- T12 historia
T12_HISTORY = """
SELECT a.created_at, a.action, a.table_name, u.username,
       a.old_data ->> 'status' AS old_status,
       a.new_data ->> 'status' AS new_status,
       a.new_data ->> 'storage_location_id' AS location
FROM audit_logs a
LEFT JOIN users u ON u.id = a.user_id
WHERE a.record_id = %(document_id)s
   OR a.new_data ->> 'document_id' = CAST(%(document_id)s AS text)
ORDER BY a.id
"""


@router.get("/{document_id}/history", summary="T12. Historia obiegu dokumentu (dziennik zdarzeń)")
def document_history(document_id: UUID, user: CurrentUser = Depends(require_roles(ADMIN))):
    return db.query_all(T12_HISTORY, {"document_id": document_id})


# ---------------------------------------------------------------- kod kreskowy (WF.06)
@router.get("/{document_id}/barcode", summary="Kod kreskowy dokumentu jako SVG do wydruku etykiety")
def document_barcode(document_id: UUID, user: CurrentUser = Depends(get_current_user)):
    row = db.query_one("SELECT barcode, department_id FROM documents WHERE id = %s", (document_id,))
    if row is None or not _visible(user, row["department_id"]):
        raise HTTPException(404, "Nie znaleziono dokumentu")
    return Response(barcode_svg(row["barcode"]), media_type="image/svg+xml")


# ---------------------------------------------------------------- skany: podgląd i pobranie
def _scan_path(user: CurrentUser, document_id: UUID):
    row = db.query_one(
        "SELECT f.file_path, d.barcode FROM document_files f JOIN documents d ON d.id = f.document_id "
        "WHERE f.document_id = %s",
        (document_id,),
    )
    if row is None:
        raise HTTPException(404, "Dokument nie ma skanu")
    if user.role not in STAFF_ROLES:
        loan = db.query_one(
            "SELECT 1 AS ok FROM loans WHERE document_id = %s AND user_id = %s AND loan_type = 'CYFROWE' "
            "AND status = 'ZATWIERDZONE' AND due_date > now()",
            (document_id, user.id),
        )
        if loan is None:
            raise HTTPException(403, "Brak aktywnego wypożyczenia cyfrowego tego dokumentu")
    try:
        path = files.resolve(row["file_path"])
    except ValueError:
        raise HTTPException(500, "Nieprawidłowa ścieżka pliku")
    if not path.exists():
        raise HTTPException(404, "Plik skanu nie istnieje na dysku")
    return path, row["barcode"]


@router.get("/{document_id}/file/preview", summary="Podgląd skanu ze znakiem wodnym (WF.15)")
def preview_scan(document_id: UUID, user: CurrentUser = Depends(get_current_user)):
    path, _ = _scan_path(user, document_id)
    stamp = f"{user.full_name} · {date.today().isoformat()}"
    return Response(
        watermark.stamp_pdf(path, stamp),
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="podglad.pdf"', "Cache-Control": "no-store"},
    )


@router.get("/{document_id}/file/download", summary="Pobranie oryginału skanu (tylko archiwista i administrator, WF.16)")
def download_scan(document_id: UUID, user: CurrentUser = Depends(require_roles(ARCHIWISTA, ADMIN))):
    path, barcode = _scan_path(user, document_id)
    return FileResponse(path, media_type="application/pdf", filename=f"{barcode}.pdf")
