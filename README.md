# Archiwum dokumentów: baza danych i backend

Etap implementacji kursu Bazy Danych (sprawozdanie, etapy 1–2). Zakres: **PostgreSQL + backend FastAPI**.
Frontend (Streamlit), warstwa UX i testy zostają na koniec.

## Stos

PostgreSQL 18 · Python 3.14 · FastAPI · psycopg 3 (czyste SQL, pula połączeń, bez ORM) · JWT (PyJWT) · bcrypt ·
python-barcode (Code 128, SVG) · OCRmyPDF + Tesseract (język polski) · pypdf + reportlab (znak wodny) · Docker Compose.

## Uruchomienie

```bash
cp .env.example .env        # uzupełnij JWT_SECRET (min. 32 znaki)
docker compose up --build
```

- API: http://localhost:8000, dokumentacja Swagger: http://localhost:8000/docs (przycisk *Authorize* przyjmuje login i hasło)
- Skrypty z `db/` wykonują się **tylko przy pierwszym starcie na pustym wolumenie**. Po zmianie schematu: `docker compose down -v`.
- Skany leżą w wolumenie `files` (`/data/files`), pod nazwą `<id dokumentu>.pdf`.

## Struktura

```
db/01_schema.sql   tabele, CHECK-i (wartości „enumów”), indeksy        (z repozytorium)
db/02_logic.sql    widoki, procedury, triggery audytu                   (z repozytorium)
db/03_extras.sql   sekwencje numerów, sp_reject_transfer
db/04_seed.sql     dane testowe i konta deweloperskie (tylko dev)
backend/app/       main.py, config.py, db.py, security.py, errors.py, schemas.py
  routers/         auth, documents, transfers, loans, disposal, protocols, reports, admin, reference
  services/        files, ocr, watermark, barcodes
```

Zapytania transakcji T1–T12 są w routerach prawie dosłownie z PDF-a (nazwane parametry `%(nazwa)s` zamiast `:nazwa`).

## Konta deweloperskie (z `04_seed.sql`)

| login | hasło | rola |
|---|---|---|
| admin | Admin-dev-2026 | ADMIN |
| archiwista | Archiwista-dev-2026 | ARCHIWISTA |
| komisja | Komisja-dev-2026 | KOMISJA |
| kierownik.fin | Kierownik-dev-2026 | KIEROWNIK (wydział FIN) |
| pracownik.fin | Pracownik-dev-2026 | PRACOWNIK (wydział FIN) |
| pracownik.kad | Pracownik-dev-2026 | PRACOWNIK (wydział KAD) |

`stary.pracownik` to konto dezaktywowane do testu anonimizacji. **Nie używać tych haseł poza środowiskiem deweloperskim.**

## Uprawnienia (sprawdzane w backendzie przy każdym żądaniu, WNF.09)

| Operacja | Role |
|---|---|
| T1 rejestracja dokumentu, T2 spis | PRACOWNIK, KIEROWNIK (własny wydział) |
| T11 wyszukiwanie, szczegóły | wszyscy: ARCHIWISTA, KOMISJA, ADMIN widzą wszystko, pozostali własny wydział |
| Edycja metadanych | PRACOWNIK/KIEROWNIK (własny wydział), ARCHIWISTA, ADMIN; nie dla ZNISZCZONY |
| T3 przyjęcie/odrzucenie spisu, przeniesienie, T5 wydanie/zwrot, odrzucenie wniosku, T6, T7 | ARCHIWISTA |
| T4 wniosek o wypożyczenie | każdy zalogowany |
| T8 zatwierdzenie/odrzucenie brakowania | KOMISJA |
| T9, T10, zestawienie do brakowania | KIEROWNIK, ARCHIWISTA, ADMIN (WNF.12) |
| Podgląd skanu (ze znakiem wodnym) | ARCHIWISTA, KOMISJA, ADMIN albo użytkownik z zatwierdzonym wypożyczeniem cyfrowym przed `due_date` |
| Pobranie oryginału skanu | ARCHIWISTA, ADMIN |
| Konta, dziennik zdarzeń, historia dokumentu (T12), klasy JRWA (zapis) | ADMIN |
| Lokalizacje magazynowe | ARCHIWISTA, ADMIN |

## Założenia przyjęte przy implementacji

PDF i zatwierdzone ustalenia nie rozstrzygały tych kwestii. Wybrałem rozwiązanie najbliższe tekstowi PDF-a:

1. T2: dokumenty niespełniające warunków są pomijane (jak w SQL z PDF-a) i zwracane w polu `skipped`. Gdy nie zostanie żaden, transakcja jest wycofywana (422), zamiast tworzyć pusty spis. Analogicznie T7 zwraca 409, gdy wykaz jest pusty.
2. Odrzucenie wniosku o wypożyczenie nie zapisuje powodu (tabela `loans` nie ma na to kolumny).
3. Wypożyczenia cyfrowe nie zmieniają statusu po terminie. Po `due_date` wygasa dostęp do podglądu.
4. Dezaktywacja konta jest blokowana przy aktywnych wnioskach/wypożyczeniach i dla własnego konta. Hasło zanonimizowanego konta nie może zostać ustawione.
5. Hasła: tylko limit 72 bajtów (bcrypt), bez polityki złożoności. Token JWT ważny 8 h (`JWT_EXPIRE_MINUTES`), sekret min. 32 znaki.
6. Dokument niewidoczny dla użytkownika zwraca 404 (nie 403), żeby nie ujawniać jego istnienia.
7. Dziennik (`audit_logs`) obejmuje tylko sześć tabel z T12 (documents, document_files, protocols, protocol_items, loans, users) oraz zdarzenia VIEW. Zmiany w `jrwa_categories`, `storage_locations` i `departments` nie są audytowane.
8. Hierarchia lokalizacji (np. pudło bezpośrednio pod magazynem) nie jest walidowana poza ograniczeniami z `01_schema.sql`.

## Znane ograniczenia

- Blokada pobierania (WF.16) to wariant prosty: podgląd to PDF ze znakiem wodnym bez linku do pobrania. Przeglądarka nadal pozwala taki PDF zapisać.
- OCR jest synchroniczny (spójny z T1): przy dużych skanach żądanie może trwać do `OCR_TIMEOUT_SECONDS` (900 s).
- Brak migracji schematu (skrypty z `db/` tylko przy pierwszym starcie).
