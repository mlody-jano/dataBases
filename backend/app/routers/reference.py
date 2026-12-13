"""Dane słownikowe: wydziały, klasy JRWA (WF.02, WNF.01), lokalizacje magazynowe (WB.6)."""
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from psycopg import sql

from .. import db
from ..schemas import JrwaCreate, JrwaUpdate, LocationCreate, LocationType, LocationUpdate
from ..security import ADMIN, ARCHIWISTA, CurrentUser, get_current_user, require_roles
from ..services.barcodes import barcode_svg

router = APIRouter(tags=["reference"])


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


# ------------------------------------------------------------------ wydziały
@router.get("/departments", summary="Lista wydziałów")
def list_departments(user: CurrentUser = Depends(get_current_user)):
    return db.query_all("SELECT id, code, name, is_active FROM departments ORDER BY code")


# ------------------------------------------------------------------ JRWA
JRWA_COLUMNS = "id, parent_id, symbol, name, archival_category, retention_years, is_active"


@router.get("/jrwa", summary="Lista klas JRWA z wyszukiwaniem po symbolu i nazwie")
def list_jrwa(
    q: str | None = Query(None, min_length=1),
    only_active: bool = True,
    user: CurrentUser = Depends(get_current_user),
):
    return db.query_all(
        f"SELECT {JRWA_COLUMNS} FROM jrwa_categories "
        "WHERE (NOT %(only_active)s::boolean OR is_active) "
        "  AND (CAST(%(q)s AS text) IS NULL OR symbol ILIKE '%%' || %(q)s || '%%' OR name ILIKE '%%' || %(q)s || '%%') "
        "ORDER BY symbol",
        dict(q=q, only_active=only_active),
    )


@router.post("/jrwa", status_code=201, summary="WF.02. Dodanie klasy JRWA (administrator)")
def create_jrwa(body: JrwaCreate, request: Request, admin: CurrentUser = Depends(require_roles(ADMIN))):
    with db.transaction(admin.id, _ip(request)) as cur:
        return cur.execute(
            f"INSERT INTO jrwa_categories (id, parent_id, symbol, name, archival_category, retention_years) "
            f"VALUES (%s, %s, %s, %s, %s, %s) RETURNING {JRWA_COLUMNS}",
            (uuid4(), body.parent_id, body.symbol, body.name, body.archival_category, body.retention_years),
        ).fetchone()


@router.patch("/jrwa/{jrwa_id}", summary="WF.02. Edycja lub dezaktywacja klasy JRWA (administrator)")
def update_jrwa(jrwa_id: UUID, body: JrwaUpdate, request: Request, admin: CurrentUser = Depends(require_roles(ADMIN))):
    data = body.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(422, "Nie podano żadnego pola do zmiany")
    if data.get("name") is None and "name" in data or data.get("is_active") is None and "is_active" in data:
        raise HTTPException(422, "Pola name i is_active nie mogą być puste")
    assignments = sql.SQL(", ").join(sql.SQL("{} = {}").format(sql.Identifier(k), sql.Placeholder(k)) for k in data)
    with db.transaction(admin.id, _ip(request)) as cur:
        row = cur.execute(
            sql.SQL("UPDATE jrwa_categories SET {} WHERE id = %(__id)s RETURNING " + JRWA_COLUMNS).format(assignments),
            {**data, "__id": jrwa_id},
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Nie znaleziono klasy JRWA")
    return row


# ------------------------------------------------------------------ lokalizacje
LOCATION_COLUMNS = "id, parent_id, type, name, barcode, is_full, is_active"
STORAGE_ROLES = (ARCHIWISTA, ADMIN)


@router.get("/locations", summary="Lista lokalizacji magazynowych")
def list_locations(
    type: LocationType | None = None,
    parent_id: UUID | None = None,
    only_active: bool = True,
    user: CurrentUser = Depends(require_roles(*STORAGE_ROLES, ADMIN)),
):
    return db.query_all(
        f"SELECT {LOCATION_COLUMNS} FROM storage_locations "
        "WHERE (CAST(%(type)s AS varchar) IS NULL OR type = %(type)s) "
        "  AND (CAST(%(parent_id)s AS uuid) IS NULL OR parent_id = %(parent_id)s) "
        "  AND (NOT %(only_active)s::boolean OR is_active) "
        "ORDER BY type, name",
        dict(type=type, parent_id=parent_id, only_active=only_active),
    )


@router.post("/locations", status_code=201, summary="Dodanie magazynu, regału, półki lub pudła (pudło dostaje kod PUD-NNNNNN)")
def create_location(body: LocationCreate, request: Request, user: CurrentUser = Depends(require_roles(*STORAGE_ROLES, ADMIN))):
    with db.transaction(user.id, _ip(request)) as cur:
        return cur.execute(
            f"INSERT INTO storage_locations (id, parent_id, type, name, barcode) "
            f"VALUES (%(id)s, %(parent_id)s, %(type)s, %(name)s, "
            f"        CASE WHEN %(type)s::varchar = 'PUDLO' "
            f"             THEN 'PUD-' || lpad(nextval('storage_barcode_seq')::text, 6, '0') END) "
            f"RETURNING {LOCATION_COLUMNS}",
            dict(id=uuid4(), parent_id=body.parent_id, type=body.type, name=body.name),
        ).fetchone()


@router.patch("/locations/{location_id}", summary="Zmiana nazwy, aktywności lub flagi is_full")
def update_location(
    location_id: UUID, body: LocationUpdate, request: Request,
    user: CurrentUser = Depends(require_roles(*STORAGE_ROLES, ADMIN)),
):
    data = body.model_dump(exclude_unset=True)
    if not data or any(v is None for v in data.values()):
        raise HTTPException(422, "Podaj co najmniej jedno pole do zmiany (bez wartości pustych)")
    assignments = sql.SQL(", ").join(sql.SQL("{} = {}").format(sql.Identifier(k), sql.Placeholder(k)) for k in data)
    with db.transaction(user.id, _ip(request)) as cur:
        row = cur.execute(
            sql.SQL("UPDATE storage_locations SET {} WHERE id = %(__id)s RETURNING " + LOCATION_COLUMNS).format(assignments),
            {**data, "__id": location_id},
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Nie znaleziono lokalizacji")
    return row


@router.get("/locations/{location_id}/barcode", summary="Kod kreskowy pudła jako SVG do wydruku etykiety")
def location_barcode(location_id: UUID, user: CurrentUser = Depends(require_roles(*STORAGE_ROLES, ADMIN))):
    row = db.query_one("SELECT barcode FROM storage_locations WHERE id = %s", (location_id,))
    if row is None or row["barcode"] is None:
        raise HTTPException(404, "Lokalizacja nie istnieje albo nie ma kodu kreskowego")
    return Response(barcode_svg(row["barcode"]), media_type="image/svg+xml")
