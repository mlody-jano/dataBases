"""Wypożyczenia: T4 (wniosek), T5 (wydanie i zwrot), T6 (przeterminowane),
moje zaległości (WF.14), odrzucenie wniosku (WF.12)."""
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.db import client_ip, get_conn, run, transaction
from app.errors import responses
from app.schemas.common import LoanStatus
from app.schemas.loans import LoanCreate
from app.security import ADMIN, ARCHIWISTA, get_current_user, require_role

router = APIRouter(prefix="/loans", tags=["Wypożyczenia"])


@router.post("", status_code=201, summary="T4. Wniosek o wypożyczenie dokumentu lub kopii cyfrowej",
             responses=responses(401, 409, 422))
def request_loan(body: LoanCreate, request: Request,
                 user: dict = Depends(get_current_user), conn=Depends(get_conn)):
    """T4 (WB.7). Fizycznie można wypożyczyć tylko dokument ZARCHIWIZOWANY bez innego aktywnego
    wypożyczenia, cyfrowo tylko dokument ze skanem. Warunki są w samym INSERT ... SELECT:
    brak zwróconego wiersza oznacza, że dokument jest niedostępny (409)."""
    with transaction(conn, user["id"], client_ip(request)):
        row = run(conn, "t4_create_loan_request", loan_id=uuid4(), user_id=user["id"],
                  loan_type=body.loan_type, document_id=body.document_id).fetchone()
        if row is None:
            raise HTTPException(409, "Dokument jest niedostępny dla tego rodzaju wypożyczenia")
    return {"id": row["id"], "status": "WNIOSEK"}


@router.get("", summary="Lista wypożyczeń", responses=responses(401))
def list_loans(status: LoanStatus | None = None,
               limit: Annotated[int, Query(ge=1, le=200)] = 50,
               offset: Annotated[int, Query(ge=0)] = 0,
               user: dict = Depends(get_current_user), conn=Depends(get_conn)):
    """Archiwista i administrator widzą wszystkie wypożyczenia, pozostali tylko własne."""
    owner = None if user["role"] in (ARCHIWISTA, ADMIN) else user["id"]
    return run(conn, "loan_list", user_id=owner, status=status, limit=limit, offset=offset).fetchall()


@router.get("/overdue", summary="T6. Przeterminowane wypożyczenia", responses=responses(401, 403))
def overdue_loans(user: dict = Depends(require_role(ARCHIWISTA)), conn=Depends(get_conn)):
    """T6 (WB.9): widok v_overdue_loans; days_overdue rośnie codziennie."""
    return run(conn, "t6_overdue_loans").fetchall()


@router.get("/my-overdue", summary="Moje przeterminowane wypożyczenia (WF.14)", responses=responses(401))
def my_overdue(user: dict = Depends(get_current_user), conn=Depends(get_conn)):
    """WF.14: lista do powiadomienia po zalogowaniu."""
    return run(conn, "t6_my_overdue_loans", user_id=user["id"]).fetchall()


@router.post("/{loan_id}/issue", summary="T5. Zatwierdzenie wniosku i wydanie (termin zwrotu 30 dni)",
             responses=responses(401, 403, 409))
def issue_loan(loan_id: UUID, request: Request,
               user: dict = Depends(require_role(ARCHIWISTA)), conn=Depends(get_conn)):
    """T5 (WB.8). Wypożyczenie fizyczne dostaje status WYDANE, a dokument WYPOZYCZONY;
    cyfrowe dostaje status ZATWIERDZONE (dostęp do podglądu skanu do due_date)."""
    with transaction(conn, user["id"], client_ip(request)):
        loan = run(conn, "t5_issue_loan", loan_id=loan_id, archivist_id=user["id"]).fetchone()
        if loan is None:
            raise HTTPException(409, "Wniosek nie istnieje albo nie oczekuje na decyzję")
        run(conn, "t5_mark_document_loaned", loan_id=loan_id)
    return loan


@router.post("/{loan_id}/return", summary="T5. Zwrot dokumentu fizycznego", responses=responses(401, 403, 409))
def return_loan(loan_id: UUID, request: Request,
                user: dict = Depends(require_role(ARCHIWISTA)), conn=Depends(get_conn)):
    """T5 (WB.8): wypożyczenie ZWROCONE, dokument wraca do statusu ZARCHIWIZOWANY."""
    with transaction(conn, user["id"], client_ip(request)):
        if run(conn, "t5_return_loan", loan_id=loan_id).fetchone() is None:
            raise HTTPException(409, "Wypożyczenie nie istnieje albo dokument nie jest wydany")
        run(conn, "t5_mark_document_returned", loan_id=loan_id)
    return {"id": loan_id, "status": "ZWROCONE"}


@router.post("/{loan_id}/reject", summary="Odrzucenie wniosku o wypożyczenie (WF.12)",
             responses=responses(401, 403, 409))
def reject_loan(loan_id: UUID, request: Request,
                user: dict = Depends(require_role(ARCHIWISTA)), conn=Depends(get_conn)):
    with transaction(conn, user["id"], client_ip(request)):
        if run(conn, "wf12_reject_loan", loan_id=loan_id, archivist_id=user["id"]).fetchone() is None:
            raise HTTPException(409, "Wniosek nie istnieje albo nie oczekuje na decyzję")
    return {"id": loan_id, "status": "ODRZUCONE"}
