from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .. import db
from ..schemas import LoanCreate, LoanStatus
from ..security import ADMIN, ARCHIWISTA, CurrentUser, get_current_user, require_roles

router = APIRouter(prefix="/loans", tags=["loans"])


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


T4_REQUEST = """
INSERT INTO loans (id, document_id, user_id, loan_type, status)
SELECT %(loan_id)s, d.id, %(user_id)s, %(loan_type)s::varchar, 'WNIOSEK'
FROM documents d
WHERE d.id = %(document_id)s
  AND ( (%(loan_type)s::varchar = 'FIZYCZNE'
         AND d.status = 'ZARCHIWIZOWANY'
         AND NOT EXISTS (SELECT 1 FROM loans l
                         WHERE l.document_id = d.id
                           AND l.loan_type = 'FIZYCZNE'
                           AND l.status IN ('WNIOSEK', 'ZATWIERDZONE', 'WYDANE')))
     OR (%(loan_type)s::varchar = 'CYFROWE'
         AND d.status <> 'ZNISZCZONY'
         AND EXISTS (SELECT 1 FROM document_files f WHERE f.document_id = d.id)))
RETURNING id
"""


@router.post("", status_code=201, summary="T4. Wniosek o wypożyczenie dokumentu fizycznego lub kopii cyfrowej")
def request_loan(body: LoanCreate, request: Request, user: CurrentUser = Depends(get_current_user)):
    with db.transaction(user.id, _ip(request)) as cur:
        row = cur.execute(
            T4_REQUEST,
            dict(loan_id=uuid4(), user_id=user.id, loan_type=body.loan_type, document_id=body.document_id),
        ).fetchone()
    if row is None:
        raise HTTPException(409, "Dokument jest niedostępny dla tego rodzaju wypożyczenia")
    return {"id": row["id"], "status": "WNIOSEK"}


T5_APPROVE = """
UPDATE loans
SET approved_by = %(archivist_id)s,
    status = CASE loan_type WHEN 'FIZYCZNE' THEN 'WYDANE' ELSE 'ZATWIERDZONE' END,
    loaned_at = now(),
    due_date = now() + INTERVAL '30 days'
WHERE id = %(loan_id)s AND status = 'WNIOSEK'
"""
T5_DOC_ISSUED = """
UPDATE documents
SET status = 'WYPOZYCZONY'
WHERE id = (SELECT document_id FROM loans
            WHERE id = %(loan_id)s AND loan_type = 'FIZYCZNE' AND status = 'WYDANE')
"""
T5_RETURN = """
UPDATE loans
SET status = 'ZWROCONE', returned_at = now()
WHERE id = %(loan_id)s AND status = 'WYDANE'
"""
T5_DOC_RETURNED = """
UPDATE documents
SET status = 'ZARCHIWIZOWANY'
WHERE id = (SELECT document_id FROM loans WHERE id = %(loan_id)s AND status = 'ZWROCONE')
  AND status = 'WYPOZYCZONY'
"""


@router.post("/{loan_id}/approve", summary="T5. Zatwierdzenie wniosku i wydanie dokumentu (termin zwrotu 30 dni)")
def approve_loan(loan_id: UUID, request: Request, user: CurrentUser = Depends(require_roles(ARCHIWISTA, ADMIN))):
    with db.transaction(user.id, _ip(request)) as cur:
        if cur.execute(T5_APPROVE, dict(archivist_id=user.id, loan_id=loan_id)).rowcount == 0:
            raise HTTPException(409, "Wniosek nie istnieje albo nie oczekuje na decyzję")
        cur.execute(T5_DOC_ISSUED, dict(loan_id=loan_id))
        row = cur.execute("SELECT status, due_date FROM loans WHERE id = %s", (loan_id,)).fetchone()
    return {"id": loan_id, **row}


@router.post("/{loan_id}/reject", summary="WF.12. Odrzucenie wniosku o wypożyczenie")
def reject_loan(loan_id: UUID, request: Request, user: CurrentUser = Depends(require_roles(ARCHIWISTA, ADMIN))):
    with db.transaction(user.id, _ip(request)) as cur:
        if cur.execute(
            "UPDATE loans SET status = 'ODRZUCONE' WHERE id = %s AND status = 'WNIOSEK'", (loan_id,)
        ).rowcount == 0:
            raise HTTPException(409, "Wniosek nie istnieje albo nie oczekuje na decyzję")
    return {"id": loan_id, "status": "ODRZUCONE"}


@router.post("/{loan_id}/return", summary="T5. Zwrot dokumentu fizycznego")
def return_loan(loan_id: UUID, request: Request, user: CurrentUser = Depends(require_roles(ARCHIWISTA, ADMIN))):
    with db.transaction(user.id, _ip(request)) as cur:
        if cur.execute(T5_RETURN, dict(loan_id=loan_id)).rowcount == 0:
            raise HTTPException(409, "Wypożyczenie nie istnieje albo dokument nie jest wydany")
        cur.execute(T5_DOC_RETURNED, dict(loan_id=loan_id))
    return {"id": loan_id, "status": "ZWROCONE"}


LIST_LOANS = """
SELECT l.id, l.document_id, d.barcode, d.title, l.user_id, u.username, l.loan_type, l.status,
       l.loaned_at, l.due_date, l.returned_at, l.created_at
FROM loans l
JOIN documents d ON d.id = l.document_id
JOIN users u ON u.id = l.user_id
WHERE (CAST(%(user_id)s AS uuid) IS NULL OR l.user_id = %(user_id)s)
  AND (CAST(%(status)s AS varchar) IS NULL OR l.status = %(status)s)
ORDER BY l.created_at DESC
LIMIT %(limit)s OFFSET %(offset)s
"""


@router.get("", summary="Lista wypożyczeń (archiwista i administrator: wszystkie, pozostali: własne)")
def list_loans(
    status: LoanStatus | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(get_current_user),
):
    owner = None if user.role in (ARCHIWISTA, ADMIN) else user.id
    return db.query_all(LIST_LOANS, dict(user_id=owner, status=status, limit=limit, offset=offset))


T6_OVERDUE = """
SELECT loan_id, barcode, title, borrower, email, department, loaned_at, due_date::date AS due_date, days_overdue
FROM v_overdue_loans
ORDER BY days_overdue DESC
"""


@router.get("/overdue", summary="T6. Lista przeterminowanych wypożyczeń (archiwista)")
def overdue_loans(user: CurrentUser = Depends(require_roles(ARCHIWISTA, ADMIN))):
    return db.query_all(T6_OVERDUE)


@router.get("/my-overdue", summary="WF.14. Powiadomienie o przekroczonym terminie zwrotu (własne wypożyczenia)")
def my_overdue(user: CurrentUser = Depends(get_current_user)):
    return db.query_all(
        "SELECT loan_id, barcode, title, due_date::date AS due_date, days_overdue "
        "FROM v_overdue_loans WHERE user_id = %s ORDER BY days_overdue DESC",
        (user.id,),
    )
