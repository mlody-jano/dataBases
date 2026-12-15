"""Spisy zdawczo-odbiorcze: T2 (utworzenie i wysłanie), T3 (przyjęcie albo odrzucenie)."""
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.db import client_ip, get_conn, run, transaction
from app.errors import responses
from app.schemas.common import ProtocolStatus, Reason
from app.schemas.transfers import AcceptTransfer, TransferCreate
from app.security import ARCHIWISTA, KIEROWNIK, PRACOWNIK, STAFF_ROLES, get_current_user, require_role

router = APIRouter(prefix="/transfers", tags=["Spisy zdawczo-odbiorcze"])

TYPE = "PRZEKAZANIE"


@router.post("", status_code=201, summary="T2. Utworzenie i wysłanie spisu zdawczo-odbiorczego",
             responses=responses(401, 403, 422))
def create_transfer(body: TransferCreate, request: Request,
                    user: dict = Depends(require_role(PRACOWNIK, KIEROWNIK)), conn=Depends(get_conn)):
    """T2 (WB.5). Na spis trafiają tylko dokumenty własnego wydziału w statusie W_PRZYGOTOWANIU,
    pozostałe są pomijane i zwracane w polu `skipped`. Jeśli nie zostanie żaden dokument,
    cała transakcja jest wycofywana (422), więc nie powstaje pusty spis."""
    protocol_id = uuid4()
    requested = list(dict.fromkeys(body.document_ids))  # bez powtórzeń, kolejność zachowana
    with transaction(conn, user["id"], client_ip(request)):
        number = run(conn, "protocol_next_number", prefix="SZO").fetchone()["number"]
        run(conn, "t2_insert_protocol", protocol_id=protocol_id, number=number, user_id=user["id"])
        included = [r["document_id"] for r in run(
            conn, "t2_insert_items", protocol_id=protocol_id, user_id=user["id"], document_ids=requested).fetchall()]
        if not included:
            raise HTTPException(422, "Żaden ze wskazanych dokumentów nie może trafić na spis "
                                     "(wymagany status W_PRZYGOTOWANIU i własny wydział)")
        run(conn, "t2_mark_transferred", protocol_id=protocol_id)
    return {"id": protocol_id, "number": number, "status": "WYSLANY",
            "included": included, "skipped": [d for d in requested if d not in included]}


@router.get("", summary="Lista spisów zdawczo-odbiorczych", responses=responses(401))
def list_transfers(status: ProtocolStatus | None = None,
                   limit: Annotated[int, Query(ge=1, le=200)] = 50,
                   offset: Annotated[int, Query(ge=0)] = 0,
                   user: dict = Depends(get_current_user), conn=Depends(get_conn)):
    """Archiwista, komisja i administrator widzą wszystkie spisy, pozostali tylko własne."""
    owner = None if user["role"] in STAFF_ROLES else user["id"]
    return run(conn, "protocol_list", type=TYPE, status=status, created_by=owner,
               limit=limit, offset=offset).fetchall()


@router.get("/{protocol_id}", summary="Szczegóły spisu z listą dokumentów", responses=responses(401, 404))
def get_transfer(protocol_id: UUID, user: dict = Depends(get_current_user), conn=Depends(get_conn)):
    protocol = run(conn, "protocol_get", protocol_id=protocol_id, type=TYPE).fetchone()
    if protocol is None or (user["role"] not in STAFF_ROLES and protocol["created_by"] != user["id"]):
        raise HTTPException(404, "Nie znaleziono spisu")
    protocol["items"] = run(conn, "protocol_items_list", protocol_id=protocol_id).fetchall()
    return protocol


@router.post("/{protocol_id}/accept", summary="T3. Przyjęcie spisu i przydział pudła",
             responses=responses(401, 403, 409, 422))
def accept_transfer(protocol_id: UUID, body: AcceptTransfer, request: Request,
                    user: dict = Depends(require_role(ARCHIWISTA)), conn=Depends(get_conn)):
    """T3 (WB.6). Procedura sp_accept_transfer sprawdza rolę, wolne pudło i status spisu;
    przy błędzie RAISE EXCEPTION wycofuje całą transakcję (409 z treścią komunikatu)."""
    with transaction(conn, user["id"], client_ip(request)):
        run(conn, "t3_accept_transfer", protocol_id=protocol_id, archivist_id=user["id"],
            location_id=body.location_id)
    return {"id": protocol_id, "status": "ZATWIERDZONY", "location_id": body.location_id}


@router.post("/{protocol_id}/reject", summary="T3. Odrzucenie spisu z podaniem powodu",
             responses=responses(401, 403, 409, 422))
def reject_transfer(protocol_id: UUID, body: Reason, request: Request,
                    user: dict = Depends(require_role(ARCHIWISTA)), conn=Depends(get_conn)):
    """T3 (WF.08). Spis dostaje status ODRZUCONY, a dokumenty wracają do W_PRZYGOTOWANIU,
    więc wydział może je poprawić i wysłać na nowym spisie."""
    with transaction(conn, user["id"], client_ip(request)):
        if run(conn, "t3_reject_transfer", protocol_id=protocol_id, archivist_id=user["id"],
               reason=body.reason).rowcount == 0:
            raise HTTPException(409, "Spis nie istnieje albo nie oczekuje na przyjęcie")
        run(conn, "t3_return_documents", protocol_id=protocol_id)
    return {"id": protocol_id, "status": "ODRZUCONY"}
