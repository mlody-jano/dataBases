-- Każde zapytanie zaczyna się od linii "-- name: <nazwa>". Backend wczytuje plik
-- i wykonuje zapytania po nazwie, przekazując parametry jako słownik.

-- Kontekst dziennika i logowanie

-- name: set_audit_context
-- Pierwsze zapytanie każdej transakcji: przekazuje triggerowi fn_audit, kto wykonuje operację
SELECT set_config('app.user_id', %(user_id)s::text, true),
       set_config('app.ip_address', coalesce(%(ip_address)s::text, ''), true);

-- name: auth_get_user
-- Logowanie: backend sprawdza hasło funkcją bcrypt.checkpw na zwróconym password_hash
SELECT id, username, password_hash, role, department_id, first_name, last_name, is_active
FROM users
WHERE username = %(username)s;

-- name: auth_get_user_by_id
SELECT id, username, role, department_id, first_name, last_name, is_active
FROM users
WHERE id = %(user_id)s;

-- T1. Rejestracja nowego dokumentu
-- t1_insert_document, jeśli dołączono plik, też t1_insert_file.
-- plik zapisuje się na dysk przed transakcja, jeśli transakcja się nie uda, backend go usuwa

-- name: t1_insert_document
INSERT INTO documents (id, jrwa_category_id, department_id, created_by, barcode,
                       reference_number, title, sender, recipient,
                       date_from, date_to, closed_at, status, metadata)
VALUES (%(document_id)s, %(jrwa_category_id)s, %(department_id)s, %(user_id)s,
        'DOK-' || to_char(CURRENT_DATE, 'YYYY') || '-'
               || lpad(nextval('document_barcode_seq')::text, 6, '0'),
        %(reference_number)s, %(title)s, %(sender)s, %(recipient)s,
        %(date_from)s, %(date_to)s, %(closed_at)s, 'W_PRZYGOTOWANIU', %(metadata)s)
RETURNING id, barcode;

-- name: t1_insert_file
INSERT INTO document_files (id, document_id, file_path, mime_type, ocr_text)
VALUES (%(file_id)s, %(document_id)s, %(file_path)s, 'application/pdf', %(ocr_text)s);

-- T2. Utworzenie i wysłanie spisu zdawczo-odbiorczego
-- t2_insert_protocol, t2_insert_items, t2_mark_transferred
-- jeśli t2_insert_items nie zwróci żadnego wiersza, backend przerywa transakcję (pusty spis)

-- name: t2_insert_protocol
INSERT INTO protocols (id, type, number, created_by, status)
VALUES (%(protocol_id)s, 'PRZEKAZANIE', %(number)s, %(user_id)s, 'WYSLANY');

-- name: t2_insert_items
INSERT INTO protocol_items (protocol_id, document_id)
SELECT %(protocol_id)s, d.id
FROM documents d
JOIN users u ON u.id = %(user_id)s
WHERE d.id = ANY(%(document_ids)s::uuid[])
  AND d.status = 'W_PRZYGOTOWANIU'
  AND d.department_id = u.department_id
RETURNING document_id;

-- name: t2_mark_transferred
UPDATE documents
SET status = 'PRZEKAZANY'
WHERE id IN (SELECT document_id FROM protocol_items WHERE protocol_id = %(protocol_id)s);

-- T3. Przyjęcie lub odrzucenie spisu przez archiwiste

-- name: t3_accept_transfer
CALL sp_accept_transfer(%(protocol_id)s, %(archivist_id)s, %(location_id)s);

-- name: t3_reject_transfer
-- po tym t3_return_documents. 0 zmienionych wierszy = spis nie oczekuje na decyzję backend zwraca 409
UPDATE protocols
SET status = 'ODRZUCONY', approved_by = %(archivist_id)s, approved_at = now(), notes = %(reason)s
WHERE id = %(protocol_id)s AND type = 'PRZEKAZANIE' AND status = 'WYSLANY';

-- name: t3_return_documents
UPDATE documents
SET status = 'W_PRZYGOTOWANIU'
WHERE id IN (SELECT document_id FROM protocol_items WHERE protocol_id = %(protocol_id)s);

-- T4. Wniosek o wypożyczenie
-- brak zwróconego wiersza = dokument niedostępny do wypożyczenia backend zwraca 409

-- name: t4_create_loan_request
INSERT INTO loans (id, document_id, user_id, loan_type, status)
SELECT %(loan_id)s, d.id, %(user_id)s, %(loan_type)s::varchar, 'WNIOSEK'
FROM documents d
WHERE d.id = %(document_id)s
  AND (   (%(loan_type)s::varchar = 'FIZYCZNE'
           AND d.status = 'ZARCHIWIZOWANY'
           AND NOT EXISTS (SELECT 1 FROM loans l
                           WHERE l.document_id = d.id
                             AND l.loan_type = 'FIZYCZNE'
                             AND l.status IN ('WNIOSEK', 'ZATWIERDZONE', 'WYDANE')))
       OR (%(loan_type)s::varchar = 'CYFROWE'
           AND d.status <> 'ZNISZCZONY'
           AND EXISTS (SELECT 1 FROM document_files f WHERE f.document_id = d.id)))
RETURNING id;

-- T5. Wydanie i zwrot dokumentu
-- wydanie: t5_issue_loan + t5_mark_document_loaned. Zwrot: t5_return_loan + t5_mark_document_returned

-- name: t5_issue_loan
UPDATE loans
SET approved_by = %(archivist_id)s,
    status      = CASE loan_type WHEN 'FIZYCZNE' THEN 'WYDANE' ELSE 'ZATWIERDZONE' END,
    loaned_at   = now(),
    due_date    = now() + INTERVAL '30 days'
WHERE id = %(loan_id)s AND status = 'WNIOSEK'
RETURNING id, loan_type, status, due_date;

-- name: t5_mark_document_loaned
UPDATE documents
SET status = 'WYPOZYCZONY'
WHERE id = (SELECT document_id FROM loans
            WHERE id = %(loan_id)s AND loan_type = 'FIZYCZNE' AND status = 'WYDANE');

-- name: t5_return_loan
UPDATE loans
SET status = 'ZWROCONE', returned_at = now()
WHERE id = %(loan_id)s AND status = 'WYDANE'
RETURNING id;

-- name: t5_mark_document_returned
UPDATE documents
SET status = 'ZARCHIWIZOWANY'
WHERE id = (SELECT document_id FROM loans WHERE id = %(loan_id)s AND status = 'ZWROCONE')
  AND status = 'WYPOZYCZONY';

-- T6. Lista przeterminowanych wypożyczeń

-- name: t6_overdue_loans
SELECT loan_id, barcode, title, borrower, email, department, due_date::date AS due_date, days_overdue
FROM v_overdue_loans
ORDER BY days_overdue DESC;

-- name: t6_my_overdue_loans
-- WF.14: powiadomienie dla pracownika po zalogowaniu.
SELECT loan_id, barcode, title, due_date::date AS due_date, days_overdue
FROM v_overdue_loans
WHERE user_id = %(user_id)s
ORDER BY days_overdue DESC;

-- T7. Wykaz dokumentów do brakowania i protokół brakowania

-- name: t7_disposal_candidates
SELECT id, barcode, title, department, jrwa_symbol, archival_category, closed_at, disposal_date
FROM v_documents_for_disposal
ORDER BY disposal_date;

-- name: t7_insert_protocol
INSERT INTO protocols (id, type, number, created_by, status)
VALUES (%(protocol_id)s, 'BRAKOWANIE', %(number)s, %(archivist_id)s, 'WYSLANY');

-- name: t7_insert_items
-- brak zwróconych wierszy to nie ma dokumentów do brakowania (backend przerywa transakcję)
INSERT INTO protocol_items (protocol_id, document_id)
SELECT %(protocol_id)s, id
FROM v_documents_for_disposal
RETURNING document_id;

-- T8. Zatwierdzenie protokołu brakowania
-- t8_file_paths (ścieżki plików do usunięcia), t8_approve_disposal, a po COMMIT backend usuwa pliki z dysku

-- name: t8_file_paths
SELECT f.file_path
FROM document_files f
JOIN protocol_items pi ON pi.document_id = f.document_id
WHERE pi.protocol_id = %(protocol_id)s;

-- name: t8_approve_disposal
CALL sp_approve_disposal(%(protocol_id)s, %(member_id)s);

-- T9. Raport zapełnienia magazynu

-- name: t9_storage_report
WITH RECURSIVE tree AS (
    SELECT id AS location_id, id AS warehouse_id
    FROM storage_locations
    WHERE type = 'MAGAZYN'
  UNION ALL
    SELECT s.id, t.warehouse_id
    FROM storage_locations s
    JOIN tree t ON s.parent_id = t.location_id
)
SELECT w.name                                                        AS warehouse,
       COUNT(DISTINCT s.id) FILTER (WHERE s.type = 'PUDLO')               AS boxes,
       COUNT(DISTINCT s.id) FILTER (WHERE s.type = 'PUDLO' AND s.is_full) AS full_boxes,
       ROUND(100.0 * COUNT(DISTINCT s.id) FILTER (WHERE s.type = 'PUDLO' AND s.is_full)
             / NULLIF(COUNT(DISTINCT s.id) FILTER (WHERE s.type = 'PUDLO'), 0), 1) AS full_pct,
       COUNT(d.id)                                                   AS documents
FROM tree t
JOIN storage_locations w ON w.id = t.warehouse_id
JOIN storage_locations s ON s.id = t.location_id
LEFT JOIN documents d ON d.storage_location_id = s.id
GROUP BY w.name
ORDER BY w.name;

-- T10. Statystyki wypożyczeń według wydziałów

-- name: t10_loan_stats
SELECT dep.name                                              AS department,
       COUNT(*)                                              AS loans,
       COUNT(*) FILTER (WHERE l.loan_type = 'FIZYCZNE')      AS physical,
       COUNT(*) FILTER (WHERE l.loan_type = 'CYFROWE')       AS digital,
       COUNT(*) FILTER (WHERE l.loan_type = 'FIZYCZNE'
                          AND (l.returned_at > l.due_date
                               OR (l.returned_at IS NULL AND l.due_date < now()))) AS late
FROM loans l
JOIN users u         ON u.id   = l.user_id
JOIN departments dep ON dep.id = u.department_id
WHERE l.status <> 'ODRZUCONE'
  AND l.created_at >= make_date(%(year)s::int, 1, 1)
  AND l.created_at <  make_date(%(year)s::int + 1, 1, 1)
GROUP BY dep.name
HAVING COUNT(*) >= %(min_loans)s::int
ORDER BY loans DESC;

-- T11. Wyszukiwanie dokumentów z kontrolą dostępu
-- filtr, którego użytkownik nie podał, przekazany jako None (NULL) jest wtedy pomijany

-- name: t11_search_documents
SELECT d.id, d.barcode, d.reference_number, d.title, d.status, d.date_from,
       j.symbol AS jrwa_symbol, dep.code AS department
FROM documents d
JOIN jrwa_categories j   ON j.id   = d.jrwa_category_id
JOIN departments     dep ON dep.id = d.department_id
JOIN users           u   ON u.id   = %(user_id)s
LEFT JOIN document_files f ON f.document_id = d.id
WHERE (u.role IN ('ARCHIWISTA', 'KOMISJA', 'ADMIN') OR d.department_id = u.department_id)
  AND (%(status)s::varchar IS NULL OR d.status = %(status)s::varchar)
  AND (%(date_from)s::date IS NULL OR d.date_from >= %(date_from)s::date)
  -- WF.27: filtry po dacie końcowej, wydziale i klasie JRWA
  AND (%(date_to)s::date IS NULL OR d.date_from <= %(date_to)s::date)
  AND (%(department_id)s::uuid IS NULL OR d.department_id = %(department_id)s::uuid)
  AND (%(jrwa_category_id)s::uuid IS NULL OR d.jrwa_category_id = %(jrwa_category_id)s::uuid)
  AND (%(phrase)s::text IS NULL
       OR d.title ILIKE '%%' || %(phrase)s::text || '%%'
       OR to_tsvector('simple', coalesce(f.ocr_text, ''))
          @@ plainto_tsquery('simple', %(phrase)s::text))
ORDER BY d.date_from DESC, d.id
LIMIT %(limit)s::int OFFSET %(offset)s::int;

-- T12. Dziennik zdarzeń i historia dokumentu
-- wpisy tworzy trigger fn_audit (02_logic.sql), poniżej odczyt historii dokumentu

-- name: t12_document_history
SELECT a.created_at, a.action, a.table_name, u.username,
       a.old_data ->> 'status'              AS old_status,
       a.new_data ->> 'status'              AS new_status,
       a.new_data ->> 'storage_location_id' AS location
FROM audit_logs a
LEFT JOIN users u ON u.id = a.user_id
WHERE a.record_id = %(document_id)s
   OR a.new_data ->> 'document_id' = %(document_id)s::text
ORDER BY a.id;

-- Operacje dodatkowe z listy wymagań funkcjonalnych

-- name: doc_get_by_barcode
-- WNF.05: wyszukanie dokumentu po zeskanowaniu kodu (indeks UNIQUE na barcode)
SELECT d.id, d.barcode, d.title, d.status, d.department_id, s.name AS location
FROM documents d
LEFT JOIN storage_locations s ON s.id = d.storage_location_id
WHERE d.barcode = %(barcode)s;

-- name: wf09_move_document
CALL sp_move_document(%(document_id)s, %(archivist_id)s, %(location_id)s);

-- name: wf12_reject_loan
-- 0 zwróconych wierszy = wniosek nie istnieje albo już został rozpatrzony
UPDATE loans
SET status = 'ODRZUCONE', approved_by = %(archivist_id)s
WHERE id = %(loan_id)s AND status = 'WNIOSEK'
RETURNING id;

-- name: wf19_reject_disposal
CALL sp_reject_disposal(%(protocol_id)s, %(member_id)s, %(reason)s);

-- name: wf20_deactivate_user
UPDATE users
SET is_active = FALSE
WHERE id = %(target_user_id)s AND is_active
RETURNING id;

-- name: wf23_log_document_view
-- otwarcie szczegółów dokumentu (trigger nie widzi odczytów, więc wpis dodaje backend)
INSERT INTO audit_logs (user_id, action, table_name, record_id, ip_address)
VALUES (%(user_id)s, 'VIEW', 'documents', %(document_id)s, %(ip_address)s::inet);

-- name: wf26_anonymize_user
CALL sp_anonymize_user(%(target_user_id)s, %(admin_id)s);

-- name: health_check
SELECT now() AS db_time;

-- Zapytania pomocnicze do endpointów (etap 3)

-- name: protocol_next_number
-- numer spisu (prefix SZO) albo protokołu brakowania (prefix BRK), np. SZO/2026/000001
SELECT %(prefix)s::text || '/' || to_char(CURRENT_DATE, 'YYYY') || '/'
       || lpad(nextval('protocol_number_seq')::text, 6, '0') AS number;

-- name: protocol_list
-- created_by = NULL oznacza wszystkie protokoły (archiwista, komisja, administrator)
SELECT p.id, p.type, p.number, p.status, p.created_by, u.username AS created_by_username,
       p.approved_by, p.approved_at, p.notes, p.created_at,
       (SELECT count(*) FROM protocol_items pi WHERE pi.protocol_id = p.id) AS items
FROM protocols p
JOIN users u ON u.id = p.created_by
WHERE p.type = %(type)s::varchar
  AND (%(status)s::varchar IS NULL OR p.status = %(status)s::varchar)
  AND (%(created_by)s::uuid IS NULL OR p.created_by = %(created_by)s::uuid)
ORDER BY p.created_at DESC
LIMIT %(limit)s::int OFFSET %(offset)s::int;

-- name: protocol_get
SELECT id, type, number, status, created_by, approved_by, approved_at, notes, created_at
FROM protocols
WHERE id = %(protocol_id)s AND type = %(type)s::varchar;

-- name: protocol_items_list
SELECT d.id, d.barcode, d.reference_number, d.title, d.status, dep.code AS department
FROM protocol_items pi
JOIN documents d     ON d.id   = pi.document_id
JOIN departments dep ON dep.id = d.department_id
WHERE pi.protocol_id = %(protocol_id)s
ORDER BY d.barcode;

-- name: doc_get_details
-- szczegóły dokumentu; widoczność (własny wydział albo rola z dostępem do wszystkich) sprawdza backend
SELECT d.id, d.barcode, d.reference_number, d.title, d.sender, d.recipient,
       d.date_from, d.date_to, d.closed_at, d.status, d.metadata,
       d.department_id, dep.code AS department,
       d.jrwa_category_id, j.symbol AS jrwa_symbol, j.name AS jrwa_name,
       d.storage_location_id, s.name AS location_name, s.barcode AS location_barcode,
       d.created_by, d.created_at, d.updated_at,
       EXISTS (SELECT 1 FROM document_files f WHERE f.document_id = d.id) AS has_file,
       CASE WHEN d.closed_at IS NOT NULL AND j.retention_years IS NOT NULL
            THEN make_date(EXTRACT(YEAR FROM d.closed_at)::int + 1 + j.retention_years, 1, 1)
       END AS disposal_date
FROM documents d
JOIN jrwa_categories j   ON j.id   = d.jrwa_category_id
JOIN departments     dep ON dep.id = d.department_id
LEFT JOIN storage_locations s ON s.id = d.storage_location_id
WHERE d.id = %(document_id)s;

-- name: wf04_update_document
-- WF.04: edycja metadanych (pełna podmiana pól opisowych); dokumentu zniszczonego nie zmieniamy
UPDATE documents
SET reference_number = %(reference_number)s,
    title            = %(title)s,
    sender           = %(sender)s,
    recipient        = %(recipient)s,
    date_from        = %(date_from)s,
    date_to          = %(date_to)s,
    closed_at        = %(closed_at)s
WHERE id = %(document_id)s AND status <> 'ZNISZCZONY'
RETURNING id;

-- name: loan_list
-- user_id = NULL oznacza wszystkie wypożyczenia (archiwista, administrator)
SELECT l.id, l.document_id, d.barcode, d.title, l.user_id, u.username, l.loan_type, l.status,
       l.loaned_at, l.due_date, l.returned_at, l.created_at
FROM loans l
JOIN documents d ON d.id = l.document_id
JOIN users     u ON u.id = l.user_id
WHERE (%(user_id)s::uuid IS NULL OR l.user_id = %(user_id)s::uuid)
  AND (%(status)s::varchar IS NULL OR l.status = %(status)s::varchar)
ORDER BY l.created_at DESC
LIMIT %(limit)s::int OFFSET %(offset)s::int;

-- name: file_get_scan
SELECT f.file_path, d.barcode, d.department_id
FROM document_files f
JOIN documents d ON d.id = f.document_id
WHERE f.document_id = %(document_id)s;

-- name: loan_digital_access
-- WF.15: dostęp do skanu daje zatwierdzone wypożyczenie cyfrowe przed terminem zwrotu
SELECT 1 AS ok
FROM loans
WHERE document_id = %(document_id)s AND user_id = %(user_id)s
  AND loan_type = 'CYFROWE' AND status = 'ZATWIERDZONE' AND due_date > now();

-- Administracja (WF.20, WF.24) i słowniki (WF.02, WF.05, WNF.01)

-- name: admin_list_users
SELECT id, department_id, username, email, first_name, last_name, role, is_active, created_at, updated_at
FROM users
WHERE (%(q)s::text IS NULL
       OR username  ILIKE '%%' || %(q)s::text || '%%'
       OR last_name ILIKE '%%' || %(q)s::text || '%%'
       OR email     ILIKE '%%' || %(q)s::text || '%%')
ORDER BY username
LIMIT %(limit)s::int OFFSET %(offset)s::int;

-- name: wf20_create_user
INSERT INTO users (id, department_id, username, email, password_hash, first_name, last_name, role)
VALUES (%(user_id)s, %(department_id)s, %(username)s, %(email)s, %(password_hash)s,
        %(first_name)s, %(last_name)s, %(role)s)
RETURNING id, department_id, username, email, first_name, last_name, role, is_active, created_at, updated_at;

-- name: wf20_update_user
-- zmiana roli lub wydziału; NULL = pole bez zmian
UPDATE users
SET role          = COALESCE(%(role)s::varchar, role),
    department_id = COALESCE(%(department_id)s::uuid, department_id)
WHERE id = %(target_user_id)s
RETURNING id, department_id, username, email, first_name, last_name, role, is_active, created_at, updated_at;

-- name: wf20_user_has_active_loans
SELECT 1 AS ok
FROM loans
WHERE user_id = %(target_user_id)s AND status IN ('WNIOSEK', 'ZATWIERDZONE', 'WYDANE')
LIMIT 1;

-- name: wf20_set_password
-- konto zanonimizowane (WF.26) nie dostaje nowego hasła
UPDATE users
SET password_hash = %(password_hash)s
WHERE id = %(target_user_id)s AND username <> 'usuniety-' || id::text
RETURNING id;

-- name: wf24_audit_log_list
SELECT a.id, a.created_at, a.user_id, u.username, a.action, a.table_name, a.record_id,
       a.old_data, a.new_data, a.ip_address
FROM audit_logs a
LEFT JOIN users u ON u.id = a.user_id
WHERE (%(table_name)s::varchar IS NULL OR a.table_name = %(table_name)s::varchar)
  AND (%(record_id)s::uuid IS NULL OR a.record_id = %(record_id)s::uuid)
  AND (%(user_id)s::uuid IS NULL OR a.user_id = %(user_id)s::uuid)
  AND (%(action)s::varchar IS NULL OR a.action = %(action)s::varchar)
ORDER BY a.id DESC
LIMIT %(limit)s::int OFFSET %(offset)s::int;

-- name: dict_departments
SELECT id, code, name, is_active
FROM departments
ORDER BY code;

-- name: dict_jrwa
SELECT id, parent_id, symbol, name, archival_category, retention_years, is_active
FROM jrwa_categories
WHERE (NOT %(only_active)s::boolean OR is_active)
  AND (%(q)s::text IS NULL
       OR symbol ILIKE '%%' || %(q)s::text || '%%'
       OR name   ILIKE '%%' || %(q)s::text || '%%')
ORDER BY symbol;

-- name: wf02_create_jrwa
INSERT INTO jrwa_categories (id, parent_id, symbol, name, archival_category, retention_years)
VALUES (%(jrwa_id)s, %(parent_id)s, %(symbol)s, %(name)s, %(archival_category)s, %(retention_years)s)
RETURNING id, parent_id, symbol, name, archival_category, retention_years, is_active;

-- name: wf02_update_jrwa
-- pełna podmiana: kategoria i okres przechowywania muszą się zmieniać razem
-- (ograniczenie jrwa_categories_retention_matches_category)
UPDATE jrwa_categories
SET name              = %(name)s,
    archival_category = %(archival_category)s,
    retention_years   = %(retention_years)s,
    is_active         = %(is_active)s
WHERE id = %(jrwa_id)s
RETURNING id, parent_id, symbol, name, archival_category, retention_years, is_active;

-- name: dict_locations
SELECT id, parent_id, type, name, barcode, is_full, is_active
FROM storage_locations
WHERE (%(type)s::varchar IS NULL OR type = %(type)s::varchar)
  AND (%(parent_id)s::uuid IS NULL OR parent_id = %(parent_id)s::uuid)
  AND (NOT %(only_active)s::boolean OR is_active)
ORDER BY type, name;

-- name: wf05_create_location
-- pudło dostaje kod kreskowy z sekwencji box_barcode_seq, pozostałe lokalizacje kodu nie mają
INSERT INTO storage_locations (id, parent_id, type, name, barcode)
VALUES (%(location_id)s, %(parent_id)s, %(type)s::varchar, %(name)s,
        CASE WHEN %(type)s::varchar = 'PUDLO'
             THEN 'P-' || lpad(nextval('box_barcode_seq')::text, 4, '0') END)
RETURNING id, parent_id, type, name, barcode, is_full, is_active;

-- name: wf05_update_location
-- NULL = pole bez zmian
UPDATE storage_locations
SET name      = COALESCE(%(name)s::varchar, name),
    is_full   = COALESCE(%(is_full)s::boolean, is_full),
    is_active = COALESCE(%(is_active)s::boolean, is_active)
WHERE id = %(location_id)s
RETURNING id, parent_id, type, name, barcode, is_full, is_active;

-- name: wf05_location_barcode
SELECT barcode
FROM storage_locations
WHERE id = %(location_id)s;

-- name: doc_exists
SELECT EXISTS (SELECT 1 FROM documents WHERE id = %(document_id)s) AS exists;