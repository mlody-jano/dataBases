"""ustawienia aplikacji ze zmiennymi środowiskowymi"""
import os

def _required(name: str) -> str:
    """pobranie zmiennej środowiskowej, jeśli nie istnieje to wyjątek"""
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Brak wymaganej zmiennej środowiskowej: {name}")
    return value

DATABASE_URL = _required("DATABASE_URL")
TOKEN_SECRET = _required("TOKEN_SECRET")
TOKEN_EXPIRE_HOURS = int(os.environ.get("TOKEN_EXPIRE_HOURS", "8"))
UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "/app/uploads")