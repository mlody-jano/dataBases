"""logowanie i dane zalogowanego użytkownika"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm

from app.db import get_conn, run
from app.security import create_access_token, get_current_user, verify_password

router = APIRouter(prefix="/auth", tags=["Logowanie"])

@router.post("/login", summary="Logowanie zwracające token JWT")
def login(form_data: OAuth2PasswordRequestForm = Depends(), conn=Depends(get_conn)):
    user = run(conn, "auth_get_user", username=form_data.username).fetchone()
    if not user or not user["is_active"]:
        raise HTTPException(status_code=401, detail="Nieprawidłowa nazwa użytkownika lub hasło")
    if not verify_password(form_data.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Nieprawidłowa nazwa użytkownika lub hasło")
    access_token = create_access_token(user["id"])
    return {"access_token": access_token, "token_type": "bearer"}

@router.get("/me", summary="Dane aktualnie zalogowanego użytkownika")
def me(current_user: dict = Depends(get_current_user)):
    return {"user": current_user}
