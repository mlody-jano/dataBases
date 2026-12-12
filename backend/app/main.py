from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from app.db import open_pool, close_pool, get_conn, run
from app.errors import register_error_handlers
from app.routers import auth

@asynccontextmanager
async def lifespan(app: FastAPI):
    """otwarcie i zamknięcie puli połączeń do bazy danych przy starcie i zamknięciu aplikacji"""
    open_pool()
    yield
    close_pool()

app = FastAPI(title="Archiwum", lifespan=lifespan)
app.include_router(auth.router)
register_error_handlers(app)

@app.get("/health", summary="Sprawdzenie stanu aplikacji i bazy danych")
def health(conn=Depends(get_conn)):
    """Sprawdzenie stanu aplikacji i bazy danych"""
    row = run(conn, "health_check").fetchone()
    return {"status": "ok", "db_time": row["db_time"]}