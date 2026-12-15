from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from app.db import open_pool, close_pool, get_conn, run
from app.errors import register_error_handlers
from app.routers import admin, auth, disposal, documents, files, loans, reports, transfers

@asynccontextmanager
async def lifespan(app: FastAPI):
    """otwarcie i zamknięcie puli połączeń do bazy danych przy starcie i zamknięciu aplikacji"""
    open_pool()
    yield
    close_pool()

app = FastAPI(
    title="Archiwum dokumentów – API",
    description=(
        "Backend projektu z Baz Danych: cyfrowa reprezentacja fizycznego archiwum dokumentów.\n\n"
        "Logowanie: przycisk **Authorize**, login i hasło konta testowego (np. `mzielinski` / `Archiwum123!`). "
        "Opisy endpointów odwołują się do transakcji T1–T12 i wymagań WB/WF/WNF ze sprawozdania."
    ),
    lifespan=lifespan,
)
for module in (auth, documents, transfers, loans, disposal, reports, admin, files):
    app.include_router(module.router)
register_error_handlers(app)

@app.get("/health", summary="Sprawdzenie stanu aplikacji i bazy danych", tags=["Diagnostyka"])
def health(conn=Depends(get_conn)):
    """Sprawdzenie stanu aplikacji i bazy danych"""
    row = run(conn, "health_check").fetchone()
    return {"status": "ok", "db_time": row["db_time"]}
