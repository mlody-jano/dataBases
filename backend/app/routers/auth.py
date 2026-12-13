from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm

from .. import db
from ..security import CurrentUser, create_access_token, get_current_user, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
def login(form: OAuth2PasswordRequestForm = Depends()):
    row = db.query_one(
        "SELECT id, password_hash, is_active FROM users WHERE username = %s", (form.username,)
    )
    stored = row["password_hash"] if row else None
    password_ok = verify_password(form.password, stored)  # zawsze liczy bcrypt, także dla nieistniejącego konta
    if not row or not row["is_active"] or not password_ok:
        raise HTTPException(401, "Nieprawidłowy login lub hasło", headers={"WWW-Authenticate": "Bearer"})
    return {"access_token": create_access_token(row["id"]), "token_type": "bearer"}


@router.get("/me")
def me(user: CurrentUser = Depends(get_current_user)):
    return asdict(user)
