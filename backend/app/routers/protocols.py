from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import db
from ..schemas import ProtocolStatus, ProtocolType
from ..security import STAFF_ROLES, CurrentUser, get_current_user

router = APIRouter(prefix="/protocols", tags=["protocols"])

LIST_SQL = """
SELECT p.id, p.type, p.number, p.status, p.created_by, u.username AS created_by_username,
       p.approved_by, p.approved_at, p.notes, p.created_at,
       (SELECT count(*) FROM protocol_items pi WHERE pi.protocol_id = p.id) AS items
FROM protocols p
JOIN users u ON u.id = p.created_by
WHERE (CAST(%(type)s AS varchar) IS NULL OR p.type = %(type)s)
  AND (CAST(%(status)s AS varchar) IS NULL OR p.status = %(status)s)
  AND (CAST(%(created_by)s AS uuid) IS NULL OR p.created_by = %(created_by)s)
ORDER BY p.created_at DESC
LIMIT %(limit)s OFFSET %(offset)s
"""


@router.get("", summary="Lista spisów i protokołów (archiwista, komisja, administrator: wszystkie; pozostali: własne)")
def list_protocols(
    type: ProtocolType | None = None,
    status: ProtocolStatus | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(get_current_user),
):
    owner = None if user.role in STAFF_ROLES else user.id
    return db.query_all(LIST_SQL, dict(type=type, status=status, created_by=owner, limit=limit, offset=offset))


@router.get("/{protocol_id}", summary="Szczegóły protokołu z pozycjami")
def protocol_details(protocol_id: UUID, user: CurrentUser = Depends(get_current_user)):
    protocol = db.query_one(
        "SELECT p.id, p.type, p.number, p.status, p.created_by, p.approved_by, p.approved_at, p.notes, p.created_at "
        "FROM protocols p WHERE p.id = %s", (protocol_id,))
    if protocol is None or (user.role not in STAFF_ROLES and protocol["created_by"] != user.id):
        raise HTTPException(404, "Nie znaleziono protokołu")
    protocol["items"] = db.query_all(
        "SELECT d.id, d.barcode, d.reference_number, d.title, d.status, dep.code AS department "
        "FROM protocol_items pi JOIN documents d ON d.id = pi.document_id "
        "JOIN departments dep ON dep.id = d.department_id "
        "WHERE pi.protocol_id = %s ORDER BY d.barcode", (protocol_id,))
    return protocol
