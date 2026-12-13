"""Dostęp do PostgreSQL: czyste SQL przez psycopg 3, bez ORM."""
import ipaddress
from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import settings

pool = ConnectionPool(
    settings.database_url,
    min_size=settings.db_pool_min,
    max_size=settings.db_pool_max,
    kwargs={"row_factory": dict_row},
    open=False,
)


def open_pool() -> None:
    pool.open(wait=True, timeout=30)


def close_pool() -> None:
    pool.close()


def clean_ip(ip: str | None) -> str:
    """Zwraca poprawny adres IP albo pusty napis (kolumna audit_logs.ip_address ma typ INET)."""
    try:
        return str(ipaddress.ip_address(ip))
    except (ValueError, TypeError):
        return ""


@contextmanager
def transaction(user_id=None, ip: str | None = None):
    """Jedna transakcja. Na jej początku przekazujemy bazie, kto wykonuje operację
    (wymaga tego fn_audit z 02_logic.sql). Commit przy normalnym wyjściu, rollback przy wyjątku."""
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT set_config('app.user_id', %s, true), set_config('app.ip_address', %s, true)",
                (str(user_id) if user_id else "", clean_ip(ip)),
            )
            yield cur


def query_all(sql, params=None) -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(sql, params).fetchall()


def query_one(sql, params=None) -> dict | None:
    with pool.connection() as conn:
        return conn.execute(sql, params).fetchone()
