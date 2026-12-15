-- widoki i procedury składowane wykorzystywane w transakcjach T1–T12
-- oraz w operacjach dodatkowych z listy wymagań funkcjonalnych.

-- Kody kreskowe dokumentów (WB.4)

CREATE SEQUENCE document_barcode_seq START 1;

-- Numery spisów i protokołów brakowania: SZO/RRRR/NNNNNN, BRK/RRRR/NNNNNN (T2, T7)
CREATE SEQUENCE protocol_number_seq START 1;

-- Kody kreskowe nowych pudeł: P-NNNN (WF.05); dane testowe zajmują numery poniżej 1000
CREATE SEQUENCE box_barcode_seq START 1000;

-- Automatyczne updated_at

CREATE OR REPLACE FUNCTION fn_set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END $$;

CREATE TRIGGER trg_departments_updated_at       BEFORE UPDATE ON departments       FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
CREATE TRIGGER trg_users_updated_at             BEFORE UPDATE ON users             FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
CREATE TRIGGER trg_jrwa_categories_updated_at   BEFORE UPDATE ON jrwa_categories   FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
CREATE TRIGGER trg_storage_locations_updated_at BEFORE UPDATE ON storage_locations FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
CREATE TRIGGER trg_documents_updated_at         BEFORE UPDATE ON documents         FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
CREATE TRIGGER trg_protocols_updated_at         BEFORE UPDATE ON protocols         FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();
CREATE TRIGGER trg_loans_updated_at             BEFORE UPDATE ON loans             FOR EACH ROW EXECUTE FUNCTION fn_set_updated_at();

-- Dziennik zdarzeń (WB.15, T12) 
-- Na początku każdej transakcji backend przekazuje bazie, kto wykonuje operację:
--     SELECT set_config('app.user_id',    %s, true);
--     SELECT set_config('app.ip_address', %s, true);
--
-- Pola z danymi osobowymi i treścią dokumentów nie trafiają do dziennika (WF.22). 
-- Zamiast wartości zapisywany jest znacznik:
--     "[ukryte]"    – pole miało wartość (stan przed zmianą albo pole niezmienione),
--     "[zmieniono]" – w tej operacji pole zostało zmienione.

CREATE OR REPLACE FUNCTION fn_audit() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    c_sensitive CONSTANT text[] := ARRAY['ocr_text', 'title', 'sender', 'recipient', 'metadata',
                                         'first_name', 'last_name', 'username', 'email', 'password_hash'];
    c_hidden    CONSTANT jsonb  := to_jsonb('[ukryte]'::text);
    c_changed   CONSTANT jsonb  := to_jsonb('[zmieniono]'::text);
    v_user uuid := NULLIF(current_setting('app.user_id', true), '')::uuid;
    v_ip   inet := NULLIF(current_setting('app.ip_address', true), '')::inet;
    v_old  jsonb;
    v_new  jsonb;
    k      text;
BEGIN
    IF TG_OP <> 'INSERT' THEN v_old := to_jsonb(OLD); END IF;
    IF TG_OP <> 'DELETE' THEN v_new := to_jsonb(NEW); END IF;

    FOREACH k IN ARRAY c_sensitive LOOP
        IF TG_OP = 'UPDATE' AND v_old ? k THEN
            IF (v_old -> k) IS DISTINCT FROM (v_new -> k) THEN
                v_old := jsonb_set(v_old, ARRAY[k], CASE WHEN v_old -> k = 'null' THEN 'null' ELSE c_hidden END);
                v_new := jsonb_set(v_new, ARRAY[k], c_changed);
            ELSIF v_old -> k <> 'null' THEN
                v_old := jsonb_set(v_old, ARRAY[k], c_hidden);
                v_new := jsonb_set(v_new, ARRAY[k], c_hidden);
            END IF;
        ELSE
            IF v_old ? k AND v_old -> k <> 'null' THEN v_old := jsonb_set(v_old, ARRAY[k], c_hidden); END IF;
            IF v_new ? k AND v_new -> k <> 'null' THEN v_new := jsonb_set(v_new, ARRAY[k], c_hidden); END IF;
        END IF;
    END LOOP;

    INSERT INTO audit_logs (user_id, action, table_name, record_id, old_data, new_data, ip_address)
    VALUES (v_user, TG_OP, TG_TABLE_NAME,
            COALESCE(v_new ->> 'id', v_old ->> 'id', v_new ->> 'protocol_id', v_old ->> 'protocol_id')::uuid,
            v_old, v_new, v_ip);
    RETURN NULL;
END $$;

CREATE TRIGGER trg_audit_documents      AFTER INSERT OR UPDATE OR DELETE ON documents      FOR EACH ROW EXECUTE FUNCTION fn_audit();
CREATE TRIGGER trg_audit_document_files AFTER INSERT OR UPDATE OR DELETE ON document_files FOR EACH ROW EXECUTE FUNCTION fn_audit();
CREATE TRIGGER trg_audit_protocols      AFTER INSERT OR UPDATE OR DELETE ON protocols      FOR EACH ROW EXECUTE FUNCTION fn_audit();
CREATE TRIGGER trg_audit_protocol_items AFTER INSERT OR UPDATE OR DELETE ON protocol_items FOR EACH ROW EXECUTE FUNCTION fn_audit();
CREATE TRIGGER trg_audit_loans          AFTER INSERT OR UPDATE OR DELETE ON loans          FOR EACH ROW EXECUTE FUNCTION fn_audit();
CREATE TRIGGER trg_audit_users          AFTER INSERT OR UPDATE OR DELETE ON users          FOR EACH ROW EXECUTE FUNCTION fn_audit();

-- Dziennik jest niezmienialny: blokada UPDATE i DELETE (WNF.10).
CREATE OR REPLACE FUNCTION fn_audit_logs_read_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Tabela audit_logs jest tylko do odczytu';
END $$;

CREATE TRIGGER trg_audit_logs_read_only BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION fn_audit_logs_read_only();

-- Widoki

-- T6: przeterminowane wypożyczenia fizyczne (WB.9)
CREATE OR REPLACE VIEW v_overdue_loans AS
SELECT l.id                                AS loan_id,
       l.user_id,
       d.barcode,
       d.title,
       u.first_name || ' ' || u.last_name  AS borrower,
       u.email,
       dep.name                            AS department,
       l.loaned_at,
       l.due_date,
       CURRENT_DATE - l.due_date::date     AS days_overdue
FROM loans l
JOIN documents   d   ON d.id   = l.document_id
JOIN users       u   ON u.id   = l.user_id
JOIN departments dep ON dep.id = u.department_id
WHERE l.status = 'WYDANE'
  AND l.loan_type = 'FIZYCZNE'
  AND l.due_date < now();

-- T7: dokumenty, którym upłynął okres przechowywania (WB.11, WB.12)
CREATE OR REPLACE VIEW v_documents_for_disposal AS
SELECT d.id,
       d.barcode,
       d.title,
       dep.code            AS department,
       j.symbol            AS jrwa_symbol,
       j.archival_category,
       j.retention_years,
       d.closed_at,
       make_date(EXTRACT(YEAR FROM d.closed_at)::int + 1 + j.retention_years, 1, 1) AS disposal_date
FROM documents d
JOIN jrwa_categories j   ON j.id   = d.jrwa_category_id
JOIN departments     dep ON dep.id = d.department_id
WHERE d.status = 'ZARCHIWIZOWANY'
  AND d.closed_at IS NOT NULL
  AND j.archival_category IN ('B', 'BE', 'Bc')
  AND j.retention_years IS NOT NULL
  AND make_date(EXTRACT(YEAR FROM d.closed_at)::int + 1 + j.retention_years, 1, 1) <= CURRENT_DATE
  AND NOT EXISTS (
        SELECT 1
        FROM protocol_items pi
        JOIN protocols p ON p.id = pi.protocol_id
        WHERE pi.document_id = d.id
          AND p.type = 'BRAKOWANIE'
          AND p.status IN ('SZKIC', 'WYSLANY', 'ZATWIERDZONY'));

-- Procedury składowane

-- T3: przyjęcie spisu zdawczo-odbiorczego przez archiwistę (WB.6)
CREATE OR REPLACE PROCEDURE sp_accept_transfer(p_protocol_id uuid, p_archivist_id uuid, p_location_id uuid)
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM users
                   WHERE id = p_archivist_id AND role = 'ARCHIWISTA' AND is_active) THEN
        RAISE EXCEPTION 'Spis może przyjąć tylko aktywny archiwista';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM storage_locations
                   WHERE id = p_location_id AND type = 'PUDLO' AND NOT is_full AND is_active) THEN
        RAISE EXCEPTION 'Wskazana lokalizacja nie jest wolnym pudłem';
    END IF;

    UPDATE protocols
    SET status = 'ZATWIERDZONY', approved_by = p_archivist_id, approved_at = now()
    WHERE id = p_protocol_id AND type = 'PRZEKAZANIE' AND status = 'WYSLANY';

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Spis nie istnieje albo nie oczekuje na przyjęcie';
    END IF;

    UPDATE documents d
    SET status = 'ZARCHIWIZOWANY', storage_location_id = p_location_id
    FROM protocol_items pi
    WHERE pi.document_id = d.id AND pi.protocol_id = p_protocol_id;
END $$;

-- T8: zatwierdzenie protokołu brakowania przez komisję (WB.13, WB.16, WF.25)
-- Rekord dokumentu zostaje jako dowód zniszczenia (kod, klasa JRWA, wydział, znak sprawy,
-- daty skrajne, powiązanie z protokołem). Czyszczone są pola z danymi osobowymi,
-- a tytuł zastępuje nazwa klasy JRWA. Rekordy skanów są usuwane razem z tekstem OCR.
-- Pliki z dysku backend usuwa dopiero po zatwierdzeniu transakcji
CREATE OR REPLACE PROCEDURE sp_approve_disposal(p_protocol_id uuid, p_member_id uuid)
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM users
                   WHERE id = p_member_id AND role = 'KOMISJA' AND is_active) THEN
        RAISE EXCEPTION 'Protokół brakowania może zatwierdzić tylko członek komisji';
    END IF;

    IF EXISTS (SELECT 1
               FROM protocol_items pi
               JOIN documents d       ON d.id = pi.document_id
               JOIN jrwa_categories j ON j.id = d.jrwa_category_id
               WHERE pi.protocol_id = p_protocol_id AND j.archival_category = 'A') THEN
        RAISE EXCEPTION 'Protokół zawiera materiały archiwalne kategorii A';
    END IF;

    IF EXISTS (SELECT 1
               FROM protocol_items pi
               JOIN documents d ON d.id = pi.document_id
               WHERE pi.protocol_id = p_protocol_id AND d.status <> 'ZARCHIWIZOWANY') THEN
        RAISE EXCEPTION 'Protokół zawiera dokumenty, których nie ma w archiwum (np. wypożyczone)';
    END IF;

    UPDATE protocols
    SET status = 'ZATWIERDZONY', approved_by = p_member_id, approved_at = now()
    WHERE id = p_protocol_id AND type = 'BRAKOWANIE' AND status = 'WYSLANY';

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Protokół nie istnieje albo nie oczekuje na zatwierdzenie';
    END IF;

    UPDATE documents d
    SET status              = 'ZNISZCZONY',
        storage_location_id = NULL,
        title               = j.name,
        sender              = NULL,
        recipient           = NULL,
        metadata            = NULL
    FROM protocol_items pi, jrwa_categories j
    WHERE pi.document_id = d.id
      AND pi.protocol_id = p_protocol_id
      AND j.id = d.jrwa_category_id;

    DELETE FROM document_files f
    USING protocol_items pi
    WHERE f.document_id = pi.document_id AND pi.protocol_id = p_protocol_id;
END $$;

-- WF.19: odrzucenie protokołu brakowania przez komisję.
-- Dokumenty zostają w archiwum i wracają do wykazu v_documents_for_disposal.
CREATE OR REPLACE PROCEDURE sp_reject_disposal(p_protocol_id uuid, p_member_id uuid, p_reason text)
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM users
                   WHERE id = p_member_id AND role = 'KOMISJA' AND is_active) THEN
        RAISE EXCEPTION 'Protokół brakowania może odrzucić tylko członek komisji';
    END IF;

    IF p_reason IS NULL OR btrim(p_reason) = '' THEN
        RAISE EXCEPTION 'Podaj powód odrzucenia protokołu';
    END IF;

    UPDATE protocols
    SET status = 'ODRZUCONY', approved_by = p_member_id, approved_at = now(), notes = p_reason
    WHERE id = p_protocol_id AND type = 'BRAKOWANIE' AND status = 'WYSLANY';

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Protokół nie istnieje albo nie oczekuje na decyzję komisji';
    END IF;
END $$;

-- WF.09: przeniesienie zarchiwizowanego dokumentu do innego pudła
CREATE OR REPLACE PROCEDURE sp_move_document(p_document_id uuid, p_archivist_id uuid, p_location_id uuid)
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM users
                   WHERE id = p_archivist_id AND role = 'ARCHIWISTA' AND is_active) THEN
        RAISE EXCEPTION 'Dokument może przenieść tylko aktywny archiwista';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM storage_locations
                   WHERE id = p_location_id AND type = 'PUDLO' AND NOT is_full AND is_active) THEN
        RAISE EXCEPTION 'Wskazana lokalizacja nie jest wolnym pudłem';
    END IF;

    UPDATE documents
    SET storage_location_id = p_location_id
    WHERE id = p_document_id AND status = 'ZARCHIWIZOWANY';

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Dokument nie istnieje albo nie leży w archiwum';
    END IF;
END $$;

-- WF.26: anonimizacja dezaktywowanego konta bez aktywnych wypożyczeń (WB.16)
-- Rekord konta zostaje, żeby wypożyczenia, protokoły i dziennik nadal na niego wskazywały
CREATE OR REPLACE PROCEDURE sp_anonymize_user(p_user_id uuid, p_admin_id uuid)
LANGUAGE plpgsql AS $$
DECLARE
    v_placeholder text := 'usuniety-' || p_user_id::text;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM users
                   WHERE id = p_admin_id AND role = 'ADMIN' AND is_active) THEN
        RAISE EXCEPTION 'Konto może zanonimizować tylko aktywny administrator';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM users WHERE id = p_user_id) THEN
        RAISE EXCEPTION 'Użytkownik nie istnieje';
    END IF;

    IF EXISTS (SELECT 1 FROM users WHERE id = p_user_id AND is_active) THEN
        RAISE EXCEPTION 'Anonimizować można tylko dezaktywowane konto';
    END IF;

    IF EXISTS (SELECT 1 FROM users WHERE id = p_user_id AND username = v_placeholder) THEN
        RAISE EXCEPTION 'Konto jest już zanonimizowane';
    END IF;

    IF EXISTS (SELECT 1 FROM loans
               WHERE user_id = p_user_id AND status IN ('WNIOSEK', 'ZATWIERDZONE', 'WYDANE')) THEN
        RAISE EXCEPTION 'Użytkownik ma aktywne wnioski lub wypożyczenia';
    END IF;

    UPDATE users
    SET username      = v_placeholder,
        email         = v_placeholder || '@anonim.invalid',
        first_name    = v_placeholder,
        last_name     = v_placeholder,
        password_hash = NULL
    WHERE id = p_user_id;
END $$;
