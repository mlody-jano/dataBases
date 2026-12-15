"""Zmiana wyjatkow bazy na odpowiedzi http"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg import errors

CONSTRAINT_MESSAGES: dict[str, str] = {
    "documents_date_to_after_date_from": "Data zakończenia dokumentu nie może być wcześniejsza niż data rozpoczęcia.",
    "documents_closed_at_after_date_from": "Data zamknięcia dokumentu nie może być wcześniejsza niż data rozpoczęcia.",
    "loans_due_date_after_loaned_at": "Data zwrotu nie może być wcześniejsza niż data wypożyczenia.",
    "loans_returned_after_loaned": "Data zwrotu nie może być wcześniejsza niż data wypożyczenia.",
    "users_active_has_password": "Aktywne konto musi mieć ustawione hasło.",
    "storage_locations_root_is_warehouse": "Lokalizacja główna musi być typu 'MAGAZYN'.",
    "storage_locations_not_own_parent": "Lokalizacja nie może być rodzicem samej siebie.",
    "jrwa_categories_retention_matches_category": "Okres przechowywania dokumentu musi odpowiadać kategorii JRWA.",
    "jrwa_categories_not_own_parent": "Kategoria JRWA nie może być rodzicem samej siebie.",
    "users_username_key": "Nazwa użytkownika już istnieje w bazie danych.",
    "users_email_key": "Adres e-mail już istnieje w bazie danych.",
    "departments_code_key": "Kod wydziału już istnieje w bazie danych.",
    "jrwa_categories_symbol_key": "Symbol kategorii JRWA już istnieje w bazie danych.",
    "protocols_number_key": "Numer protokołu już istnieje w bazie danych.",
    "documents_barcode_key": "Kod kreskowy dokumentu już istnieje w bazie danych.",
    "storage_locations_barcode_key": "Kod kreskowy lokalizacji już istnieje w bazie danych.",
    "document_files_document_id_key": "Plik dokumentu już istnieje w bazie danych.",
}

def _error(status_code: int, detail: str) -> JSONResponse:
    """Zwraca odpowiedź JSON z kodem statusu i szczegółami błędu."""
    return JSONResponse(
        status_code=status_code,
        content={"detail": detail},
    )

async def raise_exception_handler(request: Request, exc: errors.RaiseException) -> JSONResponse:
    return _error(409, exc.diag.message_primary)

async def check_violation_handler(request: Request, exc: errors.CheckViolation) -> JSONResponse:
    return _error(422, CONSTRAINT_MESSAGES.get(exc.diag.constraint_name, "Wartość nie spełnia wymagań ograniczenia CHECK."))

async def unique_violation_handler(request: Request, exc: errors.UniqueViolation) -> JSONResponse:
    return _error(409, CONSTRAINT_MESSAGES.get(exc.diag.constraint_name, "Wartość narusza unikalne ograniczenie."))

async def foreign_key_violation_handler(request: Request, exc: errors.ForeignKeyViolation) -> JSONResponse:
    return _error(422, "Wskazany rekord nie istnieje w bazie danych lub jest powiązany z innymi rekordami.")

async def not_null_violation_handler(request: Request, exc: errors.NotNullViolation) -> JSONResponse:
    return _error(422, f"Brak wymaganej wartości w polu {exc.diag.column_name}.")

async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    return _error(500, "Wystąpił nieoczekiwany błąd serwera.")


def register_error_handlers(app: FastAPI) -> None:
    """Rejestruje wszystkie obsługi błędów w aplikacji FastAPI."""
    app.add_exception_handler(errors.RaiseException, raise_exception_handler)
    app.add_exception_handler(errors.CheckViolation, check_violation_handler)
    app.add_exception_handler(errors.UniqueViolation, unique_violation_handler)
    app.add_exception_handler(errors.ForeignKeyViolation, foreign_key_violation_handler)
    app.add_exception_handler(errors.NotNullViolation, not_null_violation_handler)
    app.add_exception_handler(Exception, unexpected_error_handler)

# Opisy kodów błędów do dokumentacji Swaggera: responses=responses(401, 403, 409)
_DESCRIPTIONS = {
    401: "Brak tokenu, token nieprawidłowy albo wygasły",
    403: "Rola użytkownika nie pozwala na tę operację",
    404: "Nie znaleziono rekordu (albo użytkownik nie ma do niego dostępu)",
    409: "Operacja niemożliwa w obecnym stanie danych (np. komunikat z procedury składowanej)",
    413: "Plik przekracza limit rozmiaru",
    422: "Niepoprawne dane wejściowe albo naruszone ograniczenie bazy",
}


def responses(*codes: int) -> dict:
    return {code: {"description": _DESCRIPTIONS[code], "content": {"application/json": {
        "example": {"detail": _DESCRIPTIONS[code]}}}} for code in codes}
