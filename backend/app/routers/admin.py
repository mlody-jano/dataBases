"""Administracja: konta (WF.20), anonimizacja (WF.26), dziennik (WF.24), JRWA (WF.02),
lokalizacje i pudła z kodami kreskowymi (WF.05), listy słownikowe do formularzy (WNF.01)."""
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.db import client_ip, get_conn, run, transaction
from app.errors import responses
from app.schemas.admin import (
    JrwaCreate, JrwaUpdate, LocationCreate, LocationUpdate, PasswordReset, UserCreate, UserUpdate,
)
from app.schemas.common import LocationType
from app.security import ADMIN, ARCHIWISTA, get_current_user, hash_password, require_role
from app.services.barcodes import barcode_svg

router = APIRouter(prefix="/admin", tags=["Administracja"])

STORAGE_ROLES = (ARCHIWISTA, ADMIN)


# KONTA UŻYTKOWNIKÓW (WF.20, WF.26)

@router.get("/users", summary="Lista kont użytkowników", responses=responses(401, 403))
def list_users(q: Annotated[str | None, Query(min_length=1, description="Login, nazwisko albo e-mail")] = None,
               limit: Annotated[int, Query(ge=1, le=200)] = 50,
               offset: Annotated[int, Query(ge=0)] = 0,
               admin: dict = Depends(require_role(ADMIN)), conn=Depends(get_conn)):
    return run(conn, "admin_list_users", q=q, limit=limit, offset=offset).fetchall()


@router.post("/users", status_code=201, summary="Utworzenie konta (WF.20)", responses=responses(401, 403, 409, 422))
def create_user(body: UserCreate, request: Request,
                admin: dict = Depends(require_role(ADMIN)), conn=Depends(get_conn)):
    """WF.20. Hasło zapisujemy wyłącznie jako skrót bcrypt (WNF.08).
    Zajęty login albo e-mail kończy się błędem UniqueViolation, czyli 409."""
    data = body.model_dump(exclude={"password"})
    with transaction(conn, admin["id"], client_ip(request)):
        return run(conn, "wf20_create_user", user_id=uuid4(),
                   password_hash=hash_password(body.password), **data).fetchone()


@router.patch("/users/{user_id}", summary="Zmiana roli lub wydziału (WF.20)", responses=responses(401, 403, 404, 422))
def update_user(user_id: UUID, body: UserUpdate, request: Request,
                admin: dict = Depends(require_role(ADMIN)), conn=Depends(get_conn)):
    """Zmiana działa od razu, bo rola i wydział są czytane z bazy przy każdym żądaniu, a nie z tokenu."""
    with transaction(conn, admin["id"], client_ip(request)):
        row = run(conn, "wf20_update_user", target_user_id=user_id, **body.model_dump()).fetchone()
        if row is None:
            raise HTTPException(404, "Nie znaleziono użytkownika")
    return row


@router.post("/users/{user_id}/deactivate", summary="Dezaktywacja konta (WF.20)",
             responses=responses(401, 403, 404, 409))
def deactivate_user(user_id: UUID, request: Request,
                    admin: dict = Depends(require_role(ADMIN)), conn=Depends(get_conn)):
    """WF.20. Nie można dezaktywować własnego konta ani konta z aktywnym wnioskiem lub wypożyczeniem."""
    if user_id == admin["id"]:
        raise HTTPException(409, "Nie można dezaktywować własnego konta")
    with transaction(conn, admin["id"], client_ip(request)):
        if run(conn, "wf20_user_has_active_loans", target_user_id=user_id).fetchone():
            raise HTTPException(409, "Użytkownik ma aktywne wnioski lub wypożyczenia")
        if run(conn, "wf20_deactivate_user", target_user_id=user_id).fetchone() is None:
            raise HTTPException(404, "Nie znaleziono aktywnego użytkownika o tym identyfikatorze")
    return {"id": user_id, "is_active": False}


@router.post("/users/{user_id}/password", summary="Ustawienie nowego hasła użytkownika (WF.20)",
             responses=responses(401, 403, 404, 422))
def reset_password(user_id: UUID, body: PasswordReset, request: Request,
                   admin: dict = Depends(require_role(ADMIN)), conn=Depends(get_conn)):
    with transaction(conn, admin["id"], client_ip(request)):
        if run(conn, "wf20_set_password", target_user_id=user_id,
               password_hash=hash_password(body.password)).fetchone() is None:
            raise HTTPException(404, "Nie znaleziono użytkownika albo konto jest zanonimizowane")
    return {"id": user_id}


@router.post("/users/{user_id}/anonymize", summary="Anonimizacja dezaktywowanego konta (WF.26)",
             responses=responses(401, 403, 409))
def anonymize_user(user_id: UUID, request: Request,
                   admin: dict = Depends(require_role(ADMIN)), conn=Depends(get_conn)):
    """WF.26: sp_anonymize_user sprawdza, czy konto jest nieaktywne i bez aktywnych wypożyczeń."""
    with transaction(conn, admin["id"], client_ip(request)):
        run(conn, "wf26_anonymize_user", target_user_id=user_id, admin_id=admin["id"])
    return {"id": user_id, "anonymized": True}


# DZIENNIK ZDARZEŃ (WF.24)

@router.get("/audit-logs", summary="Przegląd dziennika zdarzeń (WF.24)", responses=responses(401, 403))
def audit_logs(table_name: str | None = None,
               record_id: UUID | None = None,
               user_id: UUID | None = None,
               action: Literal["INSERT", "UPDATE", "DELETE", "VIEW"] | None = None,
               limit: Annotated[int, Query(ge=1, le=500)] = 100,
               offset: Annotated[int, Query(ge=0)] = 0,
               admin: dict = Depends(require_role(ADMIN)), conn=Depends(get_conn)):
    return run(conn, "wf24_audit_log_list", table_name=table_name, record_id=record_id, user_id=user_id,
               action=action, limit=limit, offset=offset).fetchall()


# SŁOWNIKI: odczyt dla zalogowanych (WNF.01), zapis dla administratora / archiwisty

@router.get("/departments", summary="Lista wydziałów", responses=responses(401))
def list_departments(user: dict = Depends(get_current_user), conn=Depends(get_conn)):
    return run(conn, "dict_departments").fetchall()


@router.get("/jrwa", summary="Lista klas JRWA", responses=responses(401))
def list_jrwa(q: Annotated[str | None, Query(min_length=1)] = None, only_active: bool = True,
              user: dict = Depends(get_current_user), conn=Depends(get_conn)):
    return run(conn, "dict_jrwa", q=q, only_active=only_active).fetchall()


@router.post("/jrwa", status_code=201, summary="Dodanie klasy JRWA (WF.02)", responses=responses(401, 403, 409, 422))
def create_jrwa(body: JrwaCreate, request: Request,
                admin: dict = Depends(require_role(ADMIN)), conn=Depends(get_conn)):
    """WF.02. Zgodność kategorii z okresem przechowywania pilnuje CHECK
    jrwa_categories_retention_matches_category (422 z czytelnym komunikatem)."""
    with transaction(conn, admin["id"], client_ip(request)):
        return run(conn, "wf02_create_jrwa", jrwa_id=uuid4(), **body.model_dump()).fetchone()


@router.put("/jrwa/{jrwa_id}", summary="Edycja lub dezaktywacja klasy JRWA (WF.02)",
            responses=responses(401, 403, 404, 422))
def update_jrwa(jrwa_id: UUID, body: JrwaUpdate, request: Request,
                admin: dict = Depends(require_role(ADMIN)), conn=Depends(get_conn)):
    with transaction(conn, admin["id"], client_ip(request)):
        row = run(conn, "wf02_update_jrwa", jrwa_id=jrwa_id, **body.model_dump()).fetchone()
        if row is None:
            raise HTTPException(404, "Nie znaleziono klasy JRWA")
    return row


@router.get("/locations", summary="Lista lokalizacji (np. wolne pudła do T3)", responses=responses(401))
def list_locations(type: LocationType | None = None, parent_id: UUID | None = None, only_active: bool = True,
                   user: dict = Depends(get_current_user), conn=Depends(get_conn)):
    return run(conn, "dict_locations", type=type, parent_id=parent_id, only_active=only_active).fetchall()


@router.post("/locations", status_code=201, summary="Dodanie magazynu, regału, półki lub pudła (WF.05)",
             responses=responses(401, 403, 422))
def create_location(body: LocationCreate, request: Request,
                    user: dict = Depends(require_role(*STORAGE_ROLES)), conn=Depends(get_conn)):
    """WF.05. Pudło dostaje kod kreskowy P-NNNN z sekwencji box_barcode_seq.
    Magazyn nie może mieć rodzica, pozostałe typy muszą go mieć (CHECK storage_locations_root_is_warehouse)."""
    with transaction(conn, user["id"], client_ip(request)):
        return run(conn, "wf05_create_location", location_id=uuid4(), **body.model_dump()).fetchone()


@router.patch("/locations/{location_id}", summary="Zmiana nazwy, zapełnienia lub aktywności lokalizacji",
              responses=responses(401, 403, 404, 422))
def update_location(location_id: UUID, body: LocationUpdate, request: Request,
                    user: dict = Depends(require_role(*STORAGE_ROLES)), conn=Depends(get_conn)):
    with transaction(conn, user["id"], client_ip(request)):
        row = run(conn, "wf05_update_location", location_id=location_id, **body.model_dump()).fetchone()
        if row is None:
            raise HTTPException(404, "Nie znaleziono lokalizacji")
    return row


@router.get("/locations/{location_id}/barcode", summary="Kod kreskowy pudła jako SVG do etykiety (WF.05)",
            response_class=Response, responses=responses(401, 403, 404))
def location_barcode(location_id: UUID, user: dict = Depends(require_role(*STORAGE_ROLES)),
                     conn=Depends(get_conn)):
    row = run(conn, "wf05_location_barcode", location_id=location_id).fetchone()
    if row is None or row["barcode"] is None:
        raise HTTPException(404, "Lokalizacja nie istnieje albo nie ma kodu kreskowego")
    return Response(barcode_svg(row["barcode"]), media_type="image/svg+xml")
