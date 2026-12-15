"""dostep do bazy danych (PostgreSQL) i wykonywanie zapytan"""
import ipaddress
from contextlib import contextmanager

from fastapi import Request
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import DATABASE_URL
from app.queries import QUERIES

# autocommit=True: pojedyncze odczyty nie otwierają ukrytej transakcji, a blok
# conn.transaction() to prawdziwe BEGIN ... COMMIT (a nie SAVEPOINT w cudzej transakcji)
pool = ConnectionPool(DATABASE_URL, open=False, kwargs={"row_factory": dict_row, "autocommit": True})

def open_pool() -> None:
    """otwiera pulę połączeń do bazy danych"""
    pool.open(wait=True)

def close_pool() -> None:
    """zamyka pulę połączeń do bazy danych"""
    pool.close()

def get_conn():
    with pool.connection() as conn:
        yield conn


def run(conn, name: str, /, **params):
    """wykonuje zapytanie SQL o nazwie name z parametrami params
    ("/" = conn i name tylko pozycyjnie, więc parametr SQL też może się nazywać name)"""
    sql = QUERIES.get(name)
    if sql is None:
        raise ValueError(f"Nie znaleziono zapytania SQL o nazwie {name}.")
    return conn.execute(sql, params)


def client_ip(request: Request) -> str | None:
    """adres IP klienta albo None (kolumna audit_logs.ip_address ma typ INET)"""
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host))
    except (ValueError, TypeError):
        return None


@contextmanager
def transaction(conn, user_id, ip_address: str | None):
    """Transakcja zmieniająca dane. Pierwsze polecenie przekazuje triggerowi fn_audit,
    kto wykonuje operację. COMMIT przy normalnym wyjściu z bloku, ROLLBACK przy wyjątku."""
    with conn.transaction():
        run(conn, "set_audit_context", user_id=user_id, ip_address=ip_address)
        yield conn
