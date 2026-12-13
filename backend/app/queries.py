"""Wczytywanie nazwanych zapytań SQL z pliku sql/transakcje.sql."""
from pathlib import Path

SQL_FILE = Path(__file__).parent / "sql" / "transakcje.sql"
NAME_PREFIX = "-- name:"


def _save_query(queries: dict[str, str], name: str, lines: list[str]) -> None:
    """Dopisuje zapytanie SQL do słownika queries pod kluczem name."""
    if name in queries:
        raise ValueError(f"Zdublowane zapytanie o nazwie {name}.")
    if not name:
        raise ValueError(f"Brak nazwy zapytania.")
    sql = "\n".join(lines).strip()
    if not sql:
        raise ValueError(f"Brak treści zapytania o nazwie {name}.")
    queries[name] = sql


def load_queries(path: Path = SQL_FILE) -> dict[str, str]:
    """Wczytuje zapytania SQL z pliku i zwraca je jako słownik."""
    queries: dict[str, str] = {}
    current_name: str | None = None
    current_lines: list[str] = []

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(NAME_PREFIX):
            if current_name is not None:
                _save_query(queries, current_name, current_lines)
            current_name = line[len(NAME_PREFIX):].strip()
            current_lines = []
        elif current_name is not None:
            current_lines.append(line)
    if current_name is not None:
        _save_query(queries, current_name, current_lines)
    print(f"Wczytano zapytania SQL: {len(queries)} (plik: {path}).")
    return queries

QUERIES = load_queries()