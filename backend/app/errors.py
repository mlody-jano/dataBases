"""Tłumaczenie błędów PostgreSQL na odpowiedzi HTTP."""
import psycopg.errors as pe
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(pe.RaiseException)
    async def raise_exception(request: Request, exc: pe.RaiseException):
        # komunikaty z RAISE EXCEPTION w procedurach składowanych (np. "Wskazana lokalizacja nie jest wolnym pudłem")
        return JSONResponse({"detail": exc.diag.message_primary or str(exc)}, status_code=409)

    @app.exception_handler(pe.UniqueViolation)
    async def unique_violation(request: Request, exc: pe.UniqueViolation):
        return JSONResponse({"detail": f"Taka wartość już istnieje ({exc.diag.constraint_name})"}, status_code=409)

    @app.exception_handler(pe.CheckViolation)
    async def check_violation(request: Request, exc: pe.CheckViolation):
        return JSONResponse({"detail": f"Naruszono ograniczenie bazy danych ({exc.diag.constraint_name})"}, status_code=422)

    @app.exception_handler(pe.ForeignKeyViolation)
    async def fk_violation(request: Request, exc: pe.ForeignKeyViolation):
        return JSONResponse({"detail": f"Nieprawidłowe odwołanie do innego rekordu ({exc.diag.constraint_name})"}, status_code=422)

    @app.exception_handler(pe.NotNullViolation)
    async def not_null_violation(request: Request, exc: pe.NotNullViolation):
        return JSONResponse({"detail": f"Brak wymaganej wartości ({exc.diag.column_name})"}, status_code=422)