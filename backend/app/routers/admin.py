"""Administracja: konta użytkowników (WF.20, WF.26) i przegląd dziennika zdarzeń (WF.24)."""
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from psycopg import sql

from .. import db
from ..schemas import PasswordReset, UserCreate, UserUpdate
from ..security import ADMIN, CurrentUser, hash_password, require_roles

router = APIRouter(prefix="/admin", tags=["admin"])

USER_COLUMNS = "id, department_id, username, email, first_name, last_name, role, is_active, created_at, updated_at"
ACTIVE_LOAN_STATUSES = "('WNIOSEK', 'ZATWIERDZONE', 'WYDANE')"


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/users", summary="Lista kont użytkowników")
def list_users(
    q: str | None = Query(None, min_length=1),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: CurrentUser = Depends(require_roles(ADMIN)),
):
    return db.query_all(
        f"SELECT {USER_COLUMNS} FROM users "
        "WHERE (CAST(%(q)s AS text) IS NULL OR username ILIKE '%%' || %(q)s || '%%' "
        "       OR last_name ILIKE '%%' || %(q)s || '%%' OR email ILIKE '%%' || %(q)s || '%%') "
        "ORDER BY username LIMIT %(limit)s OFFSET %(offset)s",
        dict(q=q, limit=limit, offset=offset),
    )


@router.post("/users", status_code=201, summary="WF.20. Utworzenie konta (rola, wydział, hasło początkowe)")
def create_user(body: UserCreate, request: Request, admin: CurrentUser = Depends(require_roles(ADMIN))):
    with db.transaction(admin.id, _ip(request)) as cur:
        return cur.execute(
            f"INSERT INTO users (id, department_id, username, email, password_hash, first_name, last_name, role) "
            f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING {USER_COLUMNS}",
            (uuid4(), body.department_id, body.username, body.email, hash_password(body.password),
             body.first_name, body.last_name, body.role),
        ).fetchone()


@router.patch("/users/{user_id}", summary="WF.20. Zmiana roli, wydziału lub aktywności konta")
def update_user(user_id: UUID, body: UserUpdate, request: Request, admin: CurrentUser = Depends(require_roles(ADMIN))):
    data = body.model_dump(exclude_unset=True)
    if not data or any(v is None for v in data.values()):
        raise HTTPException(422, "Podaj co najmniej jedno pole do zmiany (bez wartości pustych)")
    with db.transaction(admin.id, _ip(request)) as cur:
        if cur.execute("SELECT 1 FROM users WHERE id = %s", (user_id,)).fetchone() is None:
            raise HTTPException(404, "Nie znaleziono użytkownika")
        if data.get("is_active") is False:
            if user_id == admin.id:
                raise HTTPException(409, "Nie można dezaktywować własnego konta")
            if cur.execute(
                f"SELECT 1 FROM loans WHERE user_id = %s AND status IN {ACTIVE_LOAN_STATUSES} LIMIT 1", (user_id,)
            ).fetchone():
                raise HTTPException(409, "Użytkownik ma aktywne wnioski lub wypożyczenia")
        assignments = sql.SQL(", ").join(sql.SQL("{} = {}").format(sql.Identifier(k), sql.Placeholder(k)) for k in data)
        return cur.execute(
            sql.SQL("UPDATE users SET {} WHERE id = %(__id)s RETURNING " + USER_COLUMNS).format(assignments),
            {**data, "__id": user_id},
        ).fetchone()


@router.post("/users/{user_id}/password", summary="Ustawienie nowego hasła użytkownika")
def reset_password(user_id: UUID, body: PasswordReset, request: Request, admin: CurrentUser = Depends(require_roles(ADMIN))):
    with db.transaction(admin.id, _ip(request)) as cur:
        row = cur.execute("SELECT username FROM users WHERE id = %s", (user_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Nie znaleziono użytkownika")
        if row["username"].startswith("usuniety-"):
            raise HTTPException(409, "Konto zostało zanonimizowane")
        cur.execute("UPDATE users SET password_hash = %s WHERE id = %s", (hash_password(body.password), user_id))
    return {"id": user_id}


@router.post("/users/{user_id}/anonymize", summary="WF.26. Anonimizacja dezaktywowanego konta (sp_anonymize_user)")
def anonymize_user(user_id: UUID, request: Request, admin: CurrentUser = Depends(require_roles(ADMIN))):
    with db.transaction(admin.id, _ip(request)) as cur:
        cur.execute("CALL sp_anonymize_user(%s, %s)", (user_id, admin.id))
    return {"id": user_id, "anonymized": True}


@router.get("/audit-logs", summary="WF.24. Przegląd dziennika zdarzeń")
def audit_logs(
    table_name: str | None = None,
    record_id: UUID | None = None,
    user_id: UUID | None = None,
    action: str | None = Query(None, pattern="^(INSERT|UPDATE|DELETE|VIEW)$"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    admin: CurrentUser = Depends(require_roles(ADMIN)),
):
    return db.query_all(
        "SELECT a.id, a.created_at, a.user_id, u.username, a.action, a.table_name, a.record_id, "
        "       a.old_data, a.new_data, a.ip_address "
        "FROM audit_logs a LEFT JOIN users u ON u.id = a.user_id "
        "WHERE (CAST(%(table_name)s AS varchar) IS NULL OR a.table_name = %(table_name)s) "
        "  AND (CAST(%(record_id)s AS uuid) IS NULL OR a.record_id = %(record_id)s) "
        "  AND (CAST(%(user_id)s AS uuid) IS NULL OR a.user_id = %(user_id)s) "
        "  AND (CAST(%(action)s AS varchar) IS NULL OR a.action = %(action)s) "
        "ORDER BY a.id DESC LIMIT %(limit)s OFFSET %(offset)s",
        dict(table_name=table_name, record_id=record_id, user_id=user_id, action=action, limit=limit, offset=offset),
    )
