# Archiwum dokumentów – projekt z Baz Danych

Aplikacja bazodanowa do obsługi cyfrowej reprezentacji fizycznego archiwum dokumentów:
rejestracja teczek, spisy zdawczo-odbiorcze, lokalizacje (magazyn → regał → półka → pudło),
wypożyczenia, brakowanie po upływie okresu przechowywania (JRWA) i dziennik zdarzeń.

Etap 3: baza danych + backend (REST API, dokumentacja w Swaggerze).

## Technologie

PostgreSQL 16 · Python 3.12 · FastAPI · psycopg 3 (czysty SQL, bez ORM) · bcrypt · PyJWT · Docker Compose

## Uruchomienie od zera

Wymagany Docker (Docker Desktop).

```bash
docker compose up --build
```

- API: http://localhost:8000, Swagger: http://localhost:8000/docs
- logowanie w Swaggerze: przycisk **Authorize**, login i hasło konta testowego
- baza: `localhost:5432`, baza / użytkownik / hasło: `archiwum`

Skrypty z `db/` wykonują się tylko przy pierwszym starcie, na pustym wolumenie.
Po zmianie plików SQL: `docker compose down -v`, a potem `docker compose up --build`.

Testowanie (DBeaver, Swagger, kolekcja Postmana w `docs/postman/`, pomiary wydajności):
[`docs/testowanie_etap3.md`](docs/testowanie_etap3.md).

Zmienne środowiskowe (wzór w `.env.example`) mają wartości domyślne w `docker-compose.yml`,
więc plik `.env` nie jest wymagany do uruchomienia lokalnego.

## Konta testowe

Hasło dla wszystkich kont: `Archiwum123!`

| Login | Rola | Wydział |
|---|---|---|
| `jkowalski` | PRACOWNIK | FIN |
| `anowak` | KIEROWNIK | FIN |
| `pwisniewska` | PRACOWNIK | KAD |
| `mzielinski` | ARCHIWISTA | ARCH |
| `kwojcik` | KOMISJA | ADM |
| `admin` | ADMIN | ADM |

## Endpointy a transakcje ze sprawozdania

| T | Transakcja | Endpoint | Rola |
|---|---|---|---|
| T1 | rejestracja dokumentu (+ skan PDF) | `POST /documents` | Pracownik, Kierownik |
| T2 | spis zdawczo-odbiorczy | `POST /transfers` | Pracownik, Kierownik |
| T3 | przyjęcie / odrzucenie spisu | `POST /transfers/{id}/accept`, `POST /transfers/{id}/reject` | Archiwista |
| T4 | wniosek o wypożyczenie | `POST /loans` | zalogowany |
| T5 | wydanie i zwrot | `POST /loans/{id}/issue`, `POST /loans/{id}/return` | Archiwista |
| T6 | przeterminowane wypożyczenia | `GET /loans/overdue`, `GET /loans/my-overdue` (WF.14) | Archiwista / właściciel |
| T7 | wykaz i protokół brakowania | `GET /disposal/candidates`, `POST /disposal/protocols` | Archiwista |
| T8 | zatwierdzenie brakowania | `POST /disposal/protocols/{id}/approve` | Komisja |
| T9 | raport zapełnienia magazynu | `GET /reports/storage` | Kierownik, Archiwista, Admin |
| T10 | statystyki wypożyczeń | `GET /reports/loans` | Kierownik, Archiwista, Admin |
| T11 | wyszukiwanie z kontrolą dostępu | `GET /documents` | zalogowany |
| T12 | historia dokumentu | `GET /documents/{id}/history` | Admin |

Operacje z wymagań funkcjonalnych spoza T1–T12:

| Wymaganie | Endpoint |
|---|---|
| WNF.05 wyszukanie po kodzie | `GET /documents/by-barcode/{barcode}` |
| WF.23 szczegóły (wpis VIEW w dzienniku) | `GET /documents/{id}` |
| WF.04 edycja metadanych | `PUT /documents/{id}` |
| WF.09 przeniesienie do innego pudła | `POST /documents/{id}/move` |
| WF.06 etykieta z kodem dokumentu | `GET /documents/{id}/barcode` |
| WF.12 odrzucenie wniosku | `POST /loans/{id}/reject` |
| WF.19 odrzucenie protokołu brakowania | `POST /disposal/protocols/{id}/reject` |
| WF.20 konta | `GET/POST /admin/users`, `PATCH /admin/users/{id}`, `POST /admin/users/{id}/deactivate`, `POST /admin/users/{id}/password` |
| WF.26 anonimizacja | `POST /admin/users/{id}/anonymize` |
| WF.24 dziennik zdarzeń | `GET /admin/audit-logs` |
| WF.02 klasy JRWA | `GET/POST /admin/jrwa`, `PUT /admin/jrwa/{id}` |
| WF.05 lokalizacje i pudła | `GET/POST /admin/locations`, `PATCH /admin/locations/{id}`, `GET /admin/locations/{id}/barcode` |
| WNF.01 słowniki do formularzy | `GET /admin/departments`, `GET /admin/jrwa`, `GET /admin/locations` |
| WF.15 / WF.16 skany | `GET /files/{document_id}/preview`, `GET /files/{document_id}/download` |

## Mapowanie błędów

| Sytuacja | Kod HTTP |
|---|---|
| brak tokenu / token nieważny | 401 |
| zła rola | 403 |
| brak rekordu (także dokument z innego wydziału) | 404 |
| `RAISE EXCEPTION` z procedury, operacja niemożliwa w obecnym stanie, `UniqueViolation` | 409 |
| zły format danych, `CheckViolation`, `ForeignKeyViolation`, `NotNullViolation` | 422 |
| plik większy niż 50 MB | 413 |
| niespodziewany błąd | 500 (bez szczegółów bazy) |

Odpowiedź błędu ma format `{"detail": "komunikat"}`.

## Struktura repozytorium

```
db/
  01_schema.sql        tabele, CHECK, klucze obce, indeksy
  02_logic.sql         sekwencje, triggery (fn_audit), widoki, procedury
  03_seed.sql          dane testowe
  dev/                 skrypty uruchamiane ręcznie (pomiary, zapytania kontrolne)
backend/app/
  main.py              aplikacja, rejestracja routerów i obsługi błędów
  config.py            ustawienia ze zmiennych środowiskowych
  db.py                pula połączeń, run(), transaction() z set_audit_context
  queries.py           wczytanie sql/transakcje.sql
  sql/transakcje.sql   wszystkie zapytania SQL (-- name: ...)
  security.py          bcrypt, JWT, role
  errors.py            błędy bazy → kody HTTP
  schemas/             modele Pydantic (walidacja wejścia)
  services/            pliki skanów na dysku, kody kreskowe
  routers/             auth, documents, transfers, loans, disposal, reports, admin, files
docs/                  diagram DBML, kolekcja Postmana, sprawozdanie
```
