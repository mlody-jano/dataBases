"""dostep do bazy danych (PostgreSQL) i wykonywanie zapytan"""
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from app.config import DATABASE_URL
from app.queries import QUERIES

pool = ConnectionPool(DATABASE_URL, open=False, kwargs={"row_factory": dict_row})

def open_pool() -> None:
    """otwiera pulę połączeń do bazy danych"""
    pool.open(wait=True)

def close_pool() -> None:
    """zamyka pulę połączeń do bazy danych"""
    pool.close()

def get_conn():
    with pool.connection() as conn:
        yield conn
    

def run(conn, name: str, **params):
    """wykonuje zapytanie SQL o nazwie name z parametrami params"""
    sql = QUERIES.get(name)
    if sql is None:
        raise ValueError(f"Nie znaleziono zapytania SQL o nazwie {name}.")
    return conn.execute(sql, params)