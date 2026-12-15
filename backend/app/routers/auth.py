"""logowanie i dane zalogowanego użytkownika"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm

from app.db import get_conn, run
from app.security import create_access_token, get_current_user, verify_password

router = APIRouter(prefix="/auth", tags=["Logowanie"])

@router.post("/login", summary="Logowanie zwracające token JWT")
def login(form_data: OAuth2PasswordRequestForm = Depends(), conn=Depends(get_conn)):
    user = run(conn, "auth_get_user", username=form_data.username).fetchone()
    # bcrypt liczymy zawsze, także dla nieistniejącego konta (patrz _DUMMY_HASH w security.py)
    password_ok = verify_password(form_data.password, user["password_hash"] if user else None)
    if not user or not user["is_active"] or not password_ok:
        raise HTTPException(status_code=401, detail="Nieprawidłowa nazwa użytkownika lub hasło",
                            headers={"WWW-Authenticate": "Bearer"})
    access_token = create_access_token(user["id"])
    return {"access_token": access_token, "token_type": "bearer"}

@router.get("/me", summary="Dane aktualnie zalogowanego użytkownika")
def me(current_user: dict = Depends(get_current_user)):
    return {"user": current_user}
