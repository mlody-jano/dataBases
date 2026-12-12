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
  AND (%(phrase)s::text IS NULL
       OR d.title ILIKE '%%' || %(phrase)s::text || '%%'
       OR to_tsvector('simple', coalesce(f.ocr_text, ''))
          @@ plainto_tsquery('simple', %(phrase)s::text))
ORDER BY d.date_from DESC
LIMIT %(limit)s::int;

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