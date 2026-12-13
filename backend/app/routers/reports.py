from datetime import date

from fastapi import APIRouter, Depends, Query

from .. import db
from ..security import REPORT_ROLES, ADMIN, CurrentUser, require_roles

router = APIRouter(prefix="/reports", tags=["reports"])

T9_WAREHOUSE_FILL = """
WITH RECURSIVE tree AS (
    SELECT id AS location_id, id AS warehouse_id
    FROM storage_locations
    WHERE type = 'MAGAZYN'
    UNION ALL
    SELECT s.id, t.warehouse_id
    FROM storage_locations s
    JOIN tree t ON s.parent_id = t.location_id
)
SELECT w.name AS warehouse,
       COUNT(DISTINCT s.id) FILTER (WHERE s.type = 'PUDLO') AS boxes,
       COUNT(DISTINCT s.id) FILTER (WHERE s.type = 'PUDLO' AND s.is_full) AS full_boxes,
       ROUND(100.0 * COUNT(DISTINCT s.id) FILTER (WHERE s.type = 'PUDLO' AND s.is_full)
             / NULLIF(COUNT(DISTINCT s.id) FILTER (WHERE s.type = 'PUDLO'), 0), 1) AS full_pct,
       COUNT(d.id) AS documents
FROM tree t
JOIN storage_locations w ON w.id = t.warehouse_id
JOIN storage_locations s ON s.id = t.location_id
LEFT JOIN documents d ON d.storage_location_id = s.id
GROUP BY w.name
ORDER BY w.name
"""

T10_LOAN_STATS = """
SELECT dep.name AS department,
       COUNT(*) AS loans,
       COUNT(*) FILTER (WHERE l.loan_type = 'FIZYCZNE') AS physical,
       COUNT(*) FILTER (WHERE l.loan_type = 'CYFROWE') AS digital,
       COUNT(*) FILTER (WHERE l.loan_type = 'FIZYCZNE'
                          AND (l.returned_at > l.due_date
                               OR (l.returned_at IS NULL AND l.due_date < now()))) AS late
FROM loans l
JOIN users u ON u.id = l.user_id
JOIN departments dep ON dep.id = u.department_id
WHERE l.status <> 'ODRZUCONE'
  AND l.created_at >= make_date(%(year)s::int, 1, 1)
  AND l.created_at < make_date(%(year)s::int + 1, 1, 1)
GROUP BY dep.name
HAVING COUNT(*) >= %(min_loans)s::int
ORDER BY loans DESC
"""


@router.get("/warehouse-fill", summary="T9. Raport zapełnienia magazynu")
def warehouse_fill(user: CurrentUser = Depends(require_roles(*REPORT_ROLES, ADMIN))):
    return db.query_all(T9_WAREHOUSE_FILL)


@router.get("/loan-stats", summary="T10. Statystyki wypożyczeń według wydziałów za wybrany rok")
def loan_stats(
    year: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
    min_loans: int = Query(1, ge=1),
    user: CurrentUser = Depends(require_roles(*REPORT_ROLES)),
):
    return db.query_all(T10_LOAN_STATS, dict(year=year, min_loans=min_loans))


@router.get("/disposal", summary="WF.31. Zestawienie dokumentów przeznaczonych do brakowania")
def disposal_candidates(user: CurrentUser = Depends(require_roles(*REPORT_ROLES, ADMIN))):
    return db.query_all(
        "SELECT id, barcode, title, department, jrwa_symbol, archival_category, retention_years, closed_at, disposal_date "
        "FROM v_documents_for_disposal ORDER BY disposal_date, barcode"
    )
