-- DANE TESTOWE (tylko środowisko deweloperskie). Symbole JRWA i dokumenty są przykładowe.
--
-- Konta deweloperskie (login / hasło):
--   admin          / Admin-dev-2026        ADMIN
--   archiwista     / Archiwista-dev-2026   ARCHIWISTA
--   komisja        / Komisja-dev-2026      KOMISJA
--   kierownik.fin  / Kierownik-dev-2026    KIEROWNIK  (wydział FIN)
--   pracownik.fin  / Pracownik-dev-2026    PRACOWNIK  (wydział FIN)
--   pracownik.kad  / Pracownik-dev-2026    PRACOWNIK  (wydział KAD)
--   stary.pracownik - konto dezaktywowane (do testu anonimizacji), bez możliwości logowania

INSERT INTO departments (id, code, name) VALUES
 ('10000000-0000-4000-8000-000000000001', 'ADM',  'Administracja'),
 ('10000000-0000-4000-8000-000000000002', 'FIN',  'Finanse'),
 ('10000000-0000-4000-8000-000000000003', 'KAD',  'Kadry'),
 ('10000000-0000-4000-8000-000000000004', 'TECH', 'Dział Techniczny'),
 ('10000000-0000-4000-8000-000000000005', 'ARC',  'Archiwum Zakładowe');

INSERT INTO users (id, department_id, username, email, password_hash, first_name, last_name, role, is_active) VALUES
 ('20000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000001', 'admin',         'admin@archiwum.local',      '$2b$12$31vVIwNUn4dK4nTE5qoLHOkFMmhMYYvYA4Ovi/Xd3MuPbeDMTGwBu', 'Adam',   'Administrator', 'ADMIN',      TRUE),
 ('20000000-0000-4000-8000-000000000002', '10000000-0000-4000-8000-000000000005', 'archiwista',    'archiwista@archiwum.local', '$2b$12$aKxXK8lNJMyA561U6KDLoOURKqqmahSVNLq/B59mhXq/Oy9s8wEq6', 'Anna',   'Archiwistka',   'ARCHIWISTA', TRUE),
 ('20000000-0000-4000-8000-000000000003', '10000000-0000-4000-8000-000000000001', 'komisja',       'komisja@archiwum.local',    '$2b$12$2hlIloKu4uaZMafsjRPld.vOCUxSr/O5XgEQt7JEhvH6FC/1LWZ0q', 'Karol',  'Komisarz',      'KOMISJA',    TRUE),
 ('20000000-0000-4000-8000-000000000004', '10000000-0000-4000-8000-000000000002', 'kierownik.fin', 'kierownik.fin@firma.local', '$2b$12$P0eqe.Wxr73tgaYORWRvfOJBAbROG.bykd97SXZzhOGW.KQ9KG.tW', 'Krystyna','Kierowniczka',  'KIEROWNIK',  TRUE),
 ('20000000-0000-4000-8000-000000000005', '10000000-0000-4000-8000-000000000002', 'pracownik.fin', 'pracownik.fin@firma.local', '$2b$12$ooJXBexpBacSsoPrMTFAu.aMoCse9JRLcbP3tjF/fm9ES2Jb.V0Cy', 'Piotr',  'Finansowy',     'PRACOWNIK',  TRUE),
 ('20000000-0000-4000-8000-000000000006', '10000000-0000-4000-8000-000000000003', 'pracownik.kad', 'pracownik.kad@firma.local', '$2b$12$ooJXBexpBacSsoPrMTFAu.aMoCse9JRLcbP3tjF/fm9ES2Jb.V0Cy', 'Paulina','Kadrowa',       'PRACOWNIK',  TRUE),
 ('20000000-0000-4000-8000-000000000007', '10000000-0000-4000-8000-000000000004', 'stary.pracownik','stary@firma.local',        NULL,                                                           'Stefan', 'Dawny',         'PRACOWNIK',  FALSE);

INSERT INTO jrwa_categories (id, symbol, name, archival_category, retention_years) VALUES
 ('30000000-0000-4000-8000-000000000001', 'A-01',   'Akty prawne i uchwały',               'A',  NULL),
 ('30000000-0000-4000-8000-000000000002', 'B5-01',  'Korespondencja bieżąca',              'B',  5),
 ('30000000-0000-4000-8000-000000000003', 'B10-01', 'Umowy i zlecenia',                    'B',  10),
 ('30000000-0000-4000-8000-000000000004', 'B50-01', 'Dokumentacja kadrowa',                'B',  50),
 ('30000000-0000-4000-8000-000000000005', 'BE5-01', 'Dokumentacja podlegająca ekspertyzie','BE', 5),
 ('30000000-0000-4000-8000-000000000006', 'Bc-01',  'Dokumentacja pomocnicza',             'Bc', 2);

INSERT INTO storage_locations (id, parent_id, type, name, barcode, is_full) VALUES
 ('40000000-0000-4000-8000-000000000001', NULL,                                   'MAGAZYN', 'Magazyn A',   NULL,         FALSE),
 ('40000000-0000-4000-8000-000000000002', '40000000-0000-4000-8000-000000000001', 'REGAL',   'Regał 1',     NULL,         FALSE),
 ('40000000-0000-4000-8000-000000000003', '40000000-0000-4000-8000-000000000002', 'POLKA',   'Półka 1',     NULL,         FALSE),
 ('40000000-0000-4000-8000-000000000004', '40000000-0000-4000-8000-000000000002', 'POLKA',   'Półka 2',     NULL,         FALSE),
 ('40000000-0000-4000-8000-000000000005', '40000000-0000-4000-8000-000000000003', 'PUDLO',   'Pudło 1',     'PUD-000001', FALSE),
 ('40000000-0000-4000-8000-000000000006', '40000000-0000-4000-8000-000000000003', 'PUDLO',   'Pudło 2',     'PUD-000002', FALSE),
 ('40000000-0000-4000-8000-000000000007', '40000000-0000-4000-8000-000000000004', 'PUDLO',   'Pudło 3',     'PUD-000003', FALSE),
 ('40000000-0000-4000-8000-000000000008', '40000000-0000-4000-8000-000000000004', 'PUDLO',   'Pudło 4',     'PUD-000004', TRUE),
 ('40000000-0000-4000-8000-000000000009', NULL,                                   'MAGAZYN', 'Magazyn B',   NULL,         FALSE),
 ('40000000-0000-4000-8000-00000000000a', '40000000-0000-4000-8000-000000000009', 'REGAL',   'Regał 1',     NULL,         FALSE),
 ('40000000-0000-4000-8000-00000000000b', '40000000-0000-4000-8000-00000000000a', 'POLKA',   'Półka 1',     NULL,         FALSE),
 ('40000000-0000-4000-8000-00000000000c', '40000000-0000-4000-8000-00000000000b', 'PUDLO',   'Pudło 5',     'PUD-000005', FALSE);
SELECT setval('storage_barcode_seq', 5);

INSERT INTO documents (id, storage_location_id, jrwa_category_id, department_id, created_by, barcode, reference_number, title, sender, recipient, date_from, date_to, closed_at, status) VALUES
 ('50000000-0000-4000-8000-000000000001', '40000000-0000-4000-8000-000000000005', '30000000-0000-4000-8000-000000000002', '10000000-0000-4000-8000-000000000002', '20000000-0000-4000-8000-000000000005', 'DOK-2026-000001', 'FIN/2014/001', 'Korespondencja z bankiem 2014',   'Bank Przykładowy', 'Finanse',  '2014-01-10', '2014-12-31', '2015-06-30', 'ZARCHIWIZOWANY'),
 ('50000000-0000-4000-8000-000000000002', '40000000-0000-4000-8000-000000000005', '30000000-0000-4000-8000-000000000003', '10000000-0000-4000-8000-000000000002', '20000000-0000-4000-8000-000000000005', 'DOK-2026-000002', 'FIN/2024/014', 'Umowa o usługi księgowe',          'Biuro Rachunkowe', 'Finanse',  '2024-01-15', '2024-12-31', '2024-03-01', 'ZARCHIWIZOWANY'),
 ('50000000-0000-4000-8000-000000000003', '40000000-0000-4000-8000-000000000006', '30000000-0000-4000-8000-000000000004', '10000000-0000-4000-8000-000000000003', '20000000-0000-4000-8000-000000000006', 'DOK-2026-000003', 'KAD/2020/007', 'Teczka osobowa (przykład)',        'Kadry',            NULL,       '2020-02-01', NULL,         '2020-12-31', 'ZARCHIWIZOWANY'),
 ('50000000-0000-4000-8000-000000000004', NULL,                                   '30000000-0000-4000-8000-000000000002', '10000000-0000-4000-8000-000000000003', '20000000-0000-4000-8000-000000000006', 'DOK-2026-000004', 'KAD/2026/003', 'Pismo w sprawie urlopów',         'Urząd',            'Kadry',    '2026-09-01', NULL,         NULL,         'W_PRZYGOTOWANIU'),
 ('50000000-0000-4000-8000-000000000005', NULL,                                   '30000000-0000-4000-8000-000000000003', '10000000-0000-4000-8000-000000000002', '20000000-0000-4000-8000-000000000005', 'DOK-2026-000005', 'FIN/2026/021', 'Umowa leasingowa',                'Leasing SA',       'Finanse',  '2026-10-05', NULL,         NULL,         'W_PRZYGOTOWANIU'),
 ('50000000-0000-4000-8000-000000000006', NULL,                                   '30000000-0000-4000-8000-000000000002', '10000000-0000-4000-8000-000000000002', '20000000-0000-4000-8000-000000000005', 'DOK-2026-000006', 'FIN/2026/022', 'Korespondencja z urzędem skarbowym','Urząd Skarbowy',  'Finanse',  '2026-10-12', NULL,         NULL,         'PRZEKAZANY'),
 ('50000000-0000-4000-8000-000000000007', '40000000-0000-4000-8000-000000000007', '30000000-0000-4000-8000-000000000003', '10000000-0000-4000-8000-000000000004', '20000000-0000-4000-8000-000000000006', 'DOK-2026-000007', 'TECH/2021/004', 'Umowa serwisowa windy',            'Windex',           'Dział Techniczny','2021-03-01','2026-03-01', '2026-03-01', 'WYPOZYCZONY'),
 ('50000000-0000-4000-8000-000000000008', '40000000-0000-4000-8000-00000000000c', '30000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000004', '20000000-0000-4000-8000-000000000006', 'DOK-2026-000008', 'TECH/2019/001', 'Uchwała zarządu nr 12/2019',       'Zarząd',           NULL,       '2019-05-20', NULL,         '2019-05-20', 'ZARCHIWIZOWANY'),
 ('50000000-0000-4000-8000-000000000009', '40000000-0000-4000-8000-000000000007', '30000000-0000-4000-8000-000000000006', '10000000-0000-4000-8000-000000000001', '20000000-0000-4000-8000-000000000001', 'DOK-2026-000009', 'ADM/2019/010', 'Notatka pomocnicza',              'Administracja',    NULL,       '2019-03-01', NULL,         '2019-06-30', 'ZARCHIWIZOWANY');
SELECT setval('document_barcode_seq', 9);

INSERT INTO protocols (id, type, number, created_by, status) VALUES
 ('60000000-0000-4000-8000-000000000001', 'PRZEKAZANIE', 'SPIS-2026-000001', '20000000-0000-4000-8000-000000000005', 'WYSLANY');
INSERT INTO protocol_items (protocol_id, document_id) VALUES
 ('60000000-0000-4000-8000-000000000001', '50000000-0000-4000-8000-000000000006');
SELECT setval('protocol_transfer_seq', 1);

INSERT INTO loans (id, document_id, user_id, approved_by, loan_type, status, loaned_at, due_date, returned_at, created_at) VALUES
 -- wydane i przeterminowane (T6)
 ('70000000-0000-4000-8000-000000000001', '50000000-0000-4000-8000-000000000007', '20000000-0000-4000-8000-000000000006', '20000000-0000-4000-8000-000000000002', 'FIZYCZNE', 'WYDANE',  now() - interval '60 days', now() - interval '30 days', NULL, now() - interval '61 days'),
 -- oczekujący wniosek
 ('70000000-0000-4000-8000-000000000002', '50000000-0000-4000-8000-000000000002', '20000000-0000-4000-8000-000000000005', NULL, 'FIZYCZNE', 'WNIOSEK', NULL, NULL, NULL, now()),
 -- zwrócone po terminie (T10)
 ('70000000-0000-4000-8000-000000000003', '50000000-0000-4000-8000-000000000003', '20000000-0000-4000-8000-000000000005', '20000000-0000-4000-8000-000000000002', 'FIZYCZNE', 'ZWROCONE', '2026-02-01 10:00', '2026-03-03 10:00', '2026-03-20 09:00', '2026-02-01 09:00');
