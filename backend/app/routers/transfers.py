from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import db
from ..schemas import AcceptTransfer, Reason, TransferCreate
from ..security import ARCHIWISTA, KIEROWNIK, PRACOWNIK, ADMIN, CurrentUser, require_roles

router = APIRouter(prefix="/transfers", tags=["transfers"])


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


T2_PROTOCOL = """
INSERT INTO protocols (id, type, number, created_by, status)
VALUES (%(protocol_id)s, 'PRZEKAZANIE',
        'SPIS-' || to_char(CURRENT_DATE, 'YYYY') || '-' || lpad(nextval('protocol_transfer_seq')::text, 6, '0'),
        %(user_id)s, 'WYSLANY')
RETURNING number
"""
T2_ITEMS = """
INSERT INTO protocol_items (protocol_id, document_id)
SELECT %(protocol_id)s, d.id
FROM documents d
JOIN users u ON u.id = %(user_id)s
WHERE d.id = ANY(%(document_ids)s)
  AND d.status = 'W_PRZYGOTOWANIU'
  AND d.department_id = u.department_id
RETURNING document_id
"""
T2_UPDATE = """
UPDATE documents
SET status = 'PRZEKAZANY'
WHERE id IN (SELECT document_id FROM protocol_items WHERE protocol_id = %(protocol_id)s)
"""


@router.post("", status_code=201, summary="T2. Utworzenie i wysłanie spisu zdawczo-odbiorczego")
def create_transfer(
    body: TransferCreate, request: Request,
    user: CurrentUser = Depends(require_roles(PRACOWNIK, KIEROWNIK, ADMIN)),
):
    protocol_id = uuid4()
    requested = list(dict.fromkeys(body.document_ids))
    with db.transaction(user.id, _ip(request)) as cur:
        number = cur.execute(T2_PROTOCOL, dict(protocol_id=protocol_id, user_id=user.id)).fetchone()["number"]
        included = [r["document_id"] for r in cur.execute(
            T2_ITEMS, dict(protocol_id=protocol_id, user_id=user.id, document_ids=requested)).fetchall()]
        if not included:
            # żaden z dokumentów nie spełnia warunków T2 (status W_PRZYGOTOWANIU i własny wydział): rollback
            raise HTTPException(422, "Żaden ze wskazanych dokumentów nie może trafić na spis")
        cur.execute(T2_UPDATE, dict(protocol_id=protocol_id))
    return {
        "id": protocol_id, "number": number, "status": "WYSLANY",
        "included": included, "skipped": [d for d in requested if d not in included],
    }


@router.post("/{protocol_id}/accept", summary="T3. Przyjęcie spisu przez archiwistę (sp_accept_transfer)")
def accept_transfer(
    protocol_id: UUID, body: AcceptTransfer, request: Request,
    user: CurrentUser = Depends(require_roles(ARCHIWISTA, ADMIN)),
):
    with db.transaction(user.id, _ip(request)) as cur:
        cur.execute("CALL sp_accept_transfer(%s, %s, %s)", (protocol_id, user.id, body.location_id))
    return {"id": protocol_id, "status": "ZATWIERDZONY"}


@router.post("/{protocol_id}/reject", summary="WF.08. Odrzucenie spisu z podaniem powodu (sp_reject_transfer)")
def reject_transfer(
    protocol_id: UUID, body: Reason, request: Request,
    user: CurrentUser = Depends(require_roles(ARCHIWISTA, ADMIN)),
):
    with db.transaction(user.id, _ip(request)) as cur:
        cur.execute("CALL sp_reject_transfer(%s, %s, %s)", (protocol_id, user.id, body.reason))
    return {"id": protocol_id, "status": "ODRZUCONY"}
