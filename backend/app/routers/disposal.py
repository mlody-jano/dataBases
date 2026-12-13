import logging
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import db
from ..schemas import Reason
from ..security import ARCHIWISTA, KOMISJA, ADMIN, CurrentUser, require_roles
from ..services import files

log = logging.getLogger(__name__)
router = APIRouter(prefix="/disposal", tags=["disposal"])


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


T7_PROTOCOL = """
INSERT INTO protocols (id, type, number, created_by, status)
VALUES (%(protocol_id)s, 'BRAKOWANIE',
        'BRAK-' || to_char(CURRENT_DATE, 'YYYY') || '-' || lpad(nextval('protocol_disposal_seq')::text, 6, '0'),
        %(archivist_id)s, 'WYSLANY')
RETURNING number
"""
T7_ITEMS = """
INSERT INTO protocol_items (protocol_id, document_id)
SELECT %(protocol_id)s, id
FROM v_documents_for_disposal
"""


@router.post("/protocols", status_code=201, summary="T7. Utworzenie rocznego protokołu brakowania z wykazu")
def create_disposal_protocol(request: Request, user: CurrentUser = Depends(require_roles(ARCHIWISTA, ADMIN))):
    protocol_id = uuid4()
    with db.transaction(user.id, _ip(request)) as cur:
        number = cur.execute(T7_PROTOCOL, dict(protocol_id=protocol_id, archivist_id=user.id)).fetchone()["number"]
        items = cur.execute(T7_ITEMS, dict(protocol_id=protocol_id)).rowcount
        if items == 0:
            raise HTTPException(409, "Brak dokumentów, którym upłynął okres przechowywania")
    return {"id": protocol_id, "number": number, "status": "WYSLANY", "items": items}


@router.post("/protocols/{protocol_id}/approve", summary="T8. Zatwierdzenie protokołu brakowania (sp_approve_disposal)")
def approve_disposal(protocol_id: UUID, request: Request, user: CurrentUser = Depends(require_roles(KOMISJA, ADMIN))):
    with db.transaction(user.id, _ip(request)) as cur:
        paths = [r["file_path"] for r in cur.execute(
            "SELECT f.file_path FROM document_files f JOIN protocol_items pi ON pi.document_id = f.document_id "
            "WHERE pi.protocol_id = %s", (protocol_id,)).fetchall()]
        cur.execute("CALL sp_approve_disposal(%s, %s)", (protocol_id, user.id))
    # pliki kasujemy dopiero po zatwierdzeniu transakcji, żeby wycofanie procedury nie zostawiło
    # rekordów wskazujących na nieistniejące pliki
    for path in paths:
        files.remove(path)
    return {"id": protocol_id, "status": "ZATWIERDZONY", "files_removed": len(paths)}


@router.post("/protocols/{protocol_id}/reject", summary="WF.19. Odrzucenie protokołu brakowania (sp_reject_disposal)")
def reject_disposal(protocol_id: UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_roles(KOMISJA, ADMIN))):
    with db.transaction(user.id, _ip(request)) as cur:
        cur.execute("CALL sp_reject_disposal(%s, %s, %s)", (protocol_id, user.id, body.reason))
    return {"id": protocol_id, "status": "ODRZUCONY"}
