-- Archiwum dokumentów – generator danych do testu wydajności
-- WNF.11: wyszukiwanie w bazie 20 000 dokumentów musi trwać krócej niż 2 s.
-- Tworzy 20 000 zarchiwizowanych dokumentów (kody TEST-000001 … TEST-020000)
-- rozłożonych po istniejących pudłach, wydziałach i klasach JRWA,
-- oraz skany z tekstem OCR dla co drugiego dokumentu.

BEGIN;

WITH boxes  AS (SELECT array_agg(id ORDER BY id) AS ids FROM storage_locations WHERE type = 'PUDLO'),
     jrwa   AS (SELECT array_agg(id ORDER BY id) AS ids FROM jrwa_categories WHERE archival_category IS NOT NULL),
     deps   AS (SELECT array_agg(id ORDER BY id) AS ids FROM departments),
     author AS (SELECT id FROM users WHERE username = 'jkowalski'),
     gen    AS (SELECT i, make_date(2012 + i % 14, 1 + i % 12, 1 + i % 28) AS date_from
                FROM generate_series(1, 20000) AS i)
INSERT INTO documents (id, storage_location_id, jrwa_category_id, department_id, created_by, barcode,
                       reference_number, title, sender, recipient, date_from, date_to, closed_at, status)
SELECT gen_random_uuid(),
       b.ids[1 + g.i % cardinality(b.ids)],
       j.ids[1 + g.i % cardinality(j.ids)],
       d.ids[1 + g.i % cardinality(d.ids)],
       a.id,
       'TEST-' || lpad(g.i::text, 6, '0'),
       'TEST.' || g.i,
       (ARRAY['Faktury zakupowe', 'Umowy z kontrahentami', 'Korespondencja ogólna',
              'Akta osobowe', 'Sprawozdanie kwartalne'])[1 + g.i % 5] || ' nr ' || g.i,
       'Kontrahent ' || (g.i % 500),
       NULL,
       g.date_from,
       g.date_from + 180,
       g.date_from + 180,
       'ZARCHIWIZOWANY'
FROM gen g, boxes b, jrwa j, deps d, author a;

INSERT INTO document_files (id, document_id, file_path, mime_type, ocr_text)
SELECT gen_random_uuid(),
       d.id,
       'scans/' || d.barcode || '.pdf',
       'application/pdf',
       d.title || ' ' ||
       (ARRAY['faktura VAT netto brutto termin płatności', 'umowa najmu lokalu użytkowego',
              'świadectwo pracy okres zatrudnienia', 'wniosek o urlop wypoczynkowy',
              'protokół odbioru dostawy'])[1 + substr(d.barcode, 6)::int % 5]
       || ' ' || d.sender
FROM documents d
WHERE d.barcode LIKE 'TEST-%'
  AND substr(d.barcode, 6)::int % 2 = 0;

COMMIT;

ANALYZE documents;
ANALYZE document_files;

SELECT count(*) AS documents_total FROM documents;
