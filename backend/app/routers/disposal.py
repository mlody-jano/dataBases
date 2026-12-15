"""Brakowanie: T7 (wykaz i protokół), T8 (zatwierdzenie), odrzucenie protokołu (WF.19)."""
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.db import client_ip, get_conn, run, transaction
from app.errors import responses
from app.schemas.common import ProtocolStatus, Reason
from app.security import ADMIN, ARCHIWISTA, KIEROWNIK, KOMISJA, require_role
from app.services import files

router = APIRouter(prefix="/disposal", tags=["Brakowanie"])

TYPE = "BRAKOWANIE"
DISPOSAL_ROLES = (ARCHIWISTA, KOMISJA, ADMIN)


@router.get("/candidates", summary="T7. Wykaz dokumentów do brakowania (WF.31)", responses=responses(401, 403))
def disposal_candidates(user: dict = Depends(require_role(ARCHIWISTA, KOMISJA, KIEROWNIK, ADMIN)),
                        conn=Depends(get_conn)):
    """T7 (WB.11, WB.12): widok v_documents_for_disposal. Wynik zależy od CURRENT_DATE."""
    return run(conn, "t7_disposal_candidates").fetchall()


@router.post("/protocols", status_code=201, summary="T7. Utworzenie protokołu brakowania z wykazu",
             responses=responses(401, 403, 409))
def create_disposal_protocol(request: Request, user: dict = Depends(require_role(ARCHIWISTA)),
                             conn=Depends(get_conn)):
    """T7. Protokół obejmuje wszystkie dokumenty z wykazu. Pusty wykaz = 409 i wycofanie transakcji."""
    protocol_id = uuid4()
    with transaction(conn, user["id"], client_ip(request)):
        number = run(conn, "protocol_next_number", prefix="BRK").fetchone()["number"]
        run(conn, "t7_insert_protocol", protocol_id=protocol_id, number=number, archivist_id=user["id"])
        items = run(conn, "t7_insert_items", protocol_id=protocol_id).fetchall()
        if not items:
            raise HTTPException(409, "Brak dokumentów, którym upłynął okres przechowywania")
    return {"id": protocol_id, "number": number, "status": "WYSLANY", "items": len(items)}


@router.get("/protocols", summary="Lista protokołów brakowania", responses=responses(401, 403))
def list_disposal_protocols(status: ProtocolStatus | None = None,
                            limit: Annotated[int, Query(ge=1, le=200)] = 50,
                            offset: Annotated[int, Query(ge=0)] = 0,
                            user: dict = Depends(require_role(*DISPOSAL_ROLES)), conn=Depends(get_conn)):
    return run(conn, "protocol_list", type=TYPE, status=status, created_by=None,
               limit=limit, offset=offset).fetchall()


@router.get("/protocols/{protocol_id}", summary="Szczegóły protokołu brakowania z listą dokumentów",
            responses=responses(401, 403, 404))
def get_disposal_protocol(protocol_id: UUID, user: dict = Depends(require_role(*DISPOSAL_ROLES)),
                          conn=Depends(get_conn)):
    protocol = run(conn, "protocol_get", protocol_id=protocol_id, type=TYPE).fetchone()
    if protocol is None:
        raise HTTPException(404, "Nie znaleziono protokołu")
    protocol["items"] = run(conn, "protocol_items_list", protocol_id=protocol_id).fetchall()
    return protocol


@router.post("/protocols/{protocol_id}/approve", summary="T8. Zatwierdzenie protokołu brakowania przez komisję",
             responses=responses(401, 403, 409))
def approve_disposal(protocol_id: UUID, request: Request,
                     user: dict = Depends(require_role(KOMISJA)), conn=Depends(get_conn)):
    """T8 (WB.13, WB.16). sp_approve_disposal zmienia dokumenty na ZNISZCZONY, czyści dane osobowe
    i usuwa rekordy skanów. Ścieżki plików pobieramy przed CALL, a pliki z dysku usuwamy
    dopiero po COMMIT: gdyby procedura się wycofała, rekordy nie wskazywałyby na usunięte pliki."""
    with transaction(conn, user["id"], client_ip(request)):
        paths = [r["file_path"] for r in run(conn, "t8_file_paths", protocol_id=protocol_id).fetchall()]
        run(conn, "t8_approve_disposal", protocol_id=protocol_id, member_id=user["id"])
    # tutaj transakcja jest już zatwierdzona
    for path in paths:
        files.remove(path)
    return {"id": protocol_id, "status": "ZATWIERDZONY", "files_removed": len(paths)}


@router.post("/protocols/{protocol_id}/reject", summary="Odrzucenie protokołu brakowania (WF.19)",
             responses=responses(401, 403, 409, 422))
def reject_disposal(protocol_id: UUID, body: Reason, request: Request,
                    user: dict = Depends(require_role(KOMISJA)), conn=Depends(get_conn)):
    """WF.19: dokumenty zostają w archiwum i wracają do wykazu T7."""
    with transaction(conn, user["id"], client_ip(request)):
        run(conn, "wf19_reject_disposal", protocol_id=protocol_id, member_id=user["id"], reason=body.reason)
    return {"id": protocol_id, "status": "ODRZUCONY"}
