from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import db
from .errors import register_error_handlers
from .routers import admin, auth, disposal, documents, loans, protocols, reference, reports, transfers


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.open_pool()
    yield
    db.close_pool()


app = FastAPI(
    title="Archiwum dokumentów: API",
    description="Backend aplikacji bazodanowej (Bazy Danych, etapy 1–2). Dokumentacja OpenAPI generowana automatycznie.",
    lifespan=lifespan,
)
register_error_handlers(app)

for module in (auth, documents, transfers, loans, disposal, protocols, reports, admin, reference):
    app.include_router(module.router)


@app.get("/health", tags=["health"])
def health():
    db.query_one("SELECT 1")
    return {"status": "ok"}