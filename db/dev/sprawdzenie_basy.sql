
-- Archiwum dokumentów – sprawdzenie bazy po uruchomieniu (DBeaver)
-- Zapytania 1–9 i 14 tylko czytają dane. Zapytania 10–12 celowo kończą się błędem,
-- scenariusz 13 zmienia dane wewnątrz transakcji i na końcu je wycofuje (ROLLBACK).

-- 1. Czy wszystko się utworzyło
SELECT
    (SELECT count(*) FROM information_schema.tables
      WHERE table_schema = 'public' AND table_type = 'BASE TABLE')                  AS tabele,
    (SELECT count(*) FROM information_schema.views WHERE table_schema = 'public')     AS widoki,
    (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
      WHERE n.nspname = 'public' AND p.prokind = 'p')                                AS procedury,
    (SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
      JOIN pg_namespace n ON n.oid = c.relnamespace
      WHERE n.nspname = 'public' AND NOT t.tgisinternal)                             AS triggery,
    (SELECT count(*) FROM pg_constraint
      WHERE contype = 'f' AND connamespace = 'public'::regnamespace)                 AS klucze_obce,
    (SELECT count(*) FROM pg_indexes WHERE schemaname = 'public')                    AS indeksy;

-- 2. Liczba wierszy w tabelach
SELECT 'departments' AS tabela, count(*) AS wiersze FROM departments
UNION ALL SELECT 'users',             count(*) FROM users
UNION ALL SELECT 'jrwa_categories',   count(*) FROM jrwa_categories
UNION ALL SELECT 'storage_locations', count(*) FROM storage_locations
UNION ALL SELECT 'documents',         count(*) FROM documents
UNION ALL SELECT 'document_files',    count(*) FROM document_files
UNION ALL SELECT 'protocols',         count(*) FROM protocols
UNION ALL SELECT 'protocol_items',    count(*) FROM protocol_items
UNION ALL SELECT 'loans',             count(*) FROM loans
UNION ALL SELECT 'audit_logs',        count(*) FROM audit_logs;

-- 3. Konta testowe (hasło dla wszystkich: Archiwum123!)
SELECT u.username, u.role, d.code AS wydzial, left(u.password_hash, 7) AS poczatek_skrotu, u.is_active
FROM users u
JOIN departments d ON d.id = u.department_id
ORDER BY u.role, u.username;

-- 4. Drzewo lokalizacji (samoreferencja + zapytanie rekurencyjne)
WITH RECURSIVE tree AS (
    SELECT id, type, name::text AS sciezka
    FROM storage_locations
    WHERE parent_id IS NULL
  UNION ALL
    SELECT s.id, s.type, t.sciezka || ' > ' || s.name
    FROM storage_locations s
    JOIN tree t ON s.parent_id = t.id
)
SELECT sciezka, type FROM tree ORDER BY sciezka;

-- 5. Dokumenty z klasą JRWA, wydziałem i miejscem w magazynie (JOIN 4 tabel)
SELECT d.barcode, d.status, j.symbol AS jrwa, j.archival_category AS kat, dep.code AS wydzial,
       s.name AS pudlo, (f.id IS NOT NULL) AS ma_skan
FROM documents d
JOIN jrwa_categories j          ON j.id   = d.jrwa_category_id
JOIN departments dep            ON dep.id = d.department_id
LEFT JOIN storage_locations s   ON s.id   = d.storage_location_id
LEFT JOIN document_files f      ON f.document_id = d.id
ORDER BY d.barcode;

-- 6. Widoki: przeterminowane wypożyczenia (T6) i dokumenty do brakowania (T7)
SELECT barcode, borrower, due_date::date AS termin, days_overdue FROM v_overdue_loans;

SELECT barcode, jrwa_symbol, archival_category, closed_at, disposal_date
FROM v_documents_for_disposal
ORDER BY disposal_date;

-- 7. Raporty: zapełnienie magazynów (T9) i wypożyczenia według wydziałów w 2026 (T10)
WITH RECURSIVE tree AS (
    SELECT id AS location_id, id AS warehouse_id FROM storage_locations WHERE type = 'MAGAZYN'
  UNION ALL
    SELECT s.id, t.warehouse_id FROM storage_locations s JOIN tree t ON s.parent_id = t.location_id
)
SELECT w.name AS magazyn,
       COUNT(DISTINCT s.id) FILTER (WHERE s.type = 'PUDLO')               AS pudla,
       COUNT(DISTINCT s.id) FILTER (WHERE s.type = 'PUDLO' AND s.is_full) AS pelne,
       COUNT(d.id)                                                        AS dokumenty
FROM tree t
JOIN storage_locations w ON w.id = t.warehouse_id
JOIN storage_locations s ON s.id = t.location_id
LEFT JOIN documents d ON d.storage_location_id = s.id
GROUP BY w.name
ORDER BY w.name;

SELECT dep.name AS wydzial, COUNT(*) AS wypozyczenia,
       COUNT(*) FILTER (WHERE l.loan_type = 'FIZYCZNE') AS fizyczne,
       COUNT(*) FILTER (WHERE l.loan_type = 'CYFROWE')  AS cyfrowe
FROM loans l
JOIN users u         ON u.id   = l.user_id
JOIN departments dep ON dep.id = u.department_id
WHERE l.status <> 'ODRZUCONE'
  AND l.created_at >= DATE '2026-01-01' AND l.created_at < DATE '2027-01-01'
GROUP BY dep.name
HAVING COUNT(*) >= 1
ORDER BY wypozyczenia DESC;

-- 8. Wyszukiwanie z kontrolą dostępu (T11): ta sama fraza, dwóch różnych użytkowników
--    jkowalski (pracownik FIN) = 20000000-...-0001, mzielinski (archiwista) = 20000000-...-0004
SELECT u.username, d.barcode, dep.code AS wydzial
FROM documents d
JOIN departments dep ON dep.id = d.department_id
JOIN users u ON u.id IN ('20000000-0000-0000-0000-000000000001', '20000000-0000-0000-0000-000000000004')
LEFT JOIN document_files f ON f.document_id = d.id
WHERE (u.role IN ('ARCHIWISTA', 'KOMISJA', 'ADMIN') OR d.department_id = u.department_id)
  AND to_tsvector('simple', coalesce(f.ocr_text, '')) @@ plainto_tsquery('simple', 'pracy')
ORDER BY u.username;

-- 9. Dziennik zdarzeń: wpisy z wczytania danych testowych i ukryte dane osobowe
SELECT table_name, action, count(*) AS wpisy, count(user_id) AS z_autorem
FROM audit_logs
GROUP BY table_name, action
ORDER BY table_name;

SELECT table_name, new_data ->> 'title' AS tytul, new_data ->> 'sender' AS nadawca,
       new_data ->> 'status' AS status
FROM audit_logs
WHERE table_name = 'documents'
ORDER BY id
LIMIT 3;

SELECT new_data ->> 'username' AS login, new_data ->> 'email' AS email,
       new_data ->> 'password_hash' AS skrot_hasla, new_data ->> 'role' AS rola
FROM audit_logs
WHERE table_name = 'users'
ORDER BY id
LIMIT 2;

-- 10. Ograniczenie CHECK, kończy się błędem storage_locations_root_is_warehouse
INSERT INTO storage_locations (id, type, name)
VALUES (gen_random_uuid(), 'REGAL', 'Regał bez rodzica');

-- 11. Niezmienialny dziennik, kończy się błędem „Tabela audit_logs jest tylko do odczytu”
UPDATE audit_logs SET action = 'VIEW' WHERE id = 1;

-- 12. Procedura odmawia, błąd „Anonimizować można tylko dezaktywowane konto”
CALL sp_anonymize_user('20000000-0000-0000-0000-000000000001', '20000000-0000-0000-0000-000000000006');

-- 13. Scenariusz w transakcji: T2 (spis) i T3 (przyjęcie), a na końcu ROLLBACK
BEGIN;

-- jkowalski tworzy spis z dwóch dokumentów w przygotowaniu
SELECT set_config('app.user_id', '20000000-0000-0000-0000-000000000001', true);

INSERT INTO protocols (id, type, number, created_by, status)
VALUES ('70000000-0000-0000-0000-000000000099', 'PRZEKAZANIE', 'SZO/FIN/2026/TEST',
        '20000000-0000-0000-0000-000000000001', 'WYSLANY');

INSERT INTO protocol_items (protocol_id, document_id)
SELECT '70000000-0000-0000-0000-000000000099', id
FROM documents
WHERE status = 'W_PRZYGOTOWANIU';

UPDATE documents SET status = 'PRZEKAZANY'
WHERE id IN (SELECT document_id FROM protocol_items
             WHERE protocol_id = '70000000-0000-0000-0000-000000000099');

-- mzielinski (archiwista) przyjmuje spis do pudła P-0002
SELECT set_config('app.user_id', '20000000-0000-0000-0000-000000000004', true);

CALL sp_accept_transfer('70000000-0000-0000-0000-000000000099',
                        '20000000-0000-0000-0000-000000000004',
                        '40000000-0000-0000-0000-000000000005');

-- wynik: dokumenty w archiwum, a w dzienniku widać, kto co zrobił
SELECT d.barcode, d.status, s.name AS pudlo
FROM documents d
JOIN storage_locations s ON s.id = d.storage_location_id
WHERE d.barcode LIKE 'DOK-2026-%'
ORDER BY d.barcode;

SELECT u.username, a.action, a.table_name, a.new_data ->> 'status' AS nowy_status
FROM audit_logs a
JOIN users u ON u.id = a.user_id
ORDER BY a.id;

ROLLBACK;

-- 14. Nazwy ograniczeń CHECK i UNIQUE: każdy klucz słownika CONSTRAINT_MESSAGES
--     w backend/app/errors.py musi mieć tu identyczny odpowiednik
SELECT conname, contype
FROM pg_constraint
WHERE contype IN ('c', 'u')          -- c = CHECK, u = UNIQUE
  AND connamespace = 'public'::regnamespace
ORDER BY conname;
