-- Uzupełnienia do 02_logic.sql: numeracja protokołów i pudeł oraz odrzucenie spisu.

-- Numery protokołów: SPIS-RRRR-NNNNNN i BRAK-RRRR-NNNNNN (numer składany w zapytaniach backendu,
-- tak samo jak kod dokumentu DOK-RRRR-NNNNNN w T1). Sekwencje nie są zerowane co roku.
CREATE SEQUENCE protocol_transfer_seq START 1;
CREATE SEQUENCE protocol_disposal_seq START 1;

-- Kody pudeł: PUD-NNNNNN (WB.4, WF.05)
CREATE SEQUENCE storage_barcode_seq START 1;

-- WF.08: odrzucenie spisu zdawczo-odbiorczego przez archiwistę.
-- Dokumenty wracają do statusu W_PRZYGOTOWANIU, więc mogą trafić na nowy spis (T2).
CREATE OR REPLACE PROCEDURE sp_reject_transfer(p_protocol_id uuid, p_archivist_id uuid, p_reason text)
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM users
                   WHERE id = p_archivist_id AND role = 'ARCHIWISTA' OR 'ADMIN' AND is_active) THEN
        RAISE EXCEPTION 'Spis może odrzucić tylko aktywny archiwista';
    END IF;

    IF p_reason IS NULL OR btrim(p_reason) = '' THEN
        RAISE EXCEPTION 'Podaj powód odrzucenia spisu';
    END IF;

    UPDATE protocols
    SET status = 'ODRZUCONY', approved_by = p_archivist_id, approved_at = now(), notes = p_reason
    WHERE id = p_protocol_id AND type = 'PRZEKAZANIE' AND status = 'WYSLANY';

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Spis nie istnieje albo nie oczekuje na przyjęcie';
    END IF;

    UPDATE documents d
    SET status = 'W_PRZYGOTOWANIU'
    FROM protocol_items pi
    WHERE pi.document_id = d.id AND pi.protocol_id = p_protocol_id AND d.status = 'PRZEKAZANY';
END $$;
