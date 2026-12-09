

-- REFERENCE DATA

CREATE TABLE storage_locations (
    id          UUID         NOT NULL PRIMARY KEY,
    parent_id   UUID         NULL,
    type        VARCHAR(20)  NOT NULL CHECK (type IN ('MAGAZYN', 'REGAL', 'POLKA', 'PUDLO')),
    name        VARCHAR(100) NOT NULL,
    barcode     VARCHAR(64)  NULL UNIQUE,
    is_full     BOOLEAN      NOT NULL DEFAULT FALSE,
    is_active   BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- lokalizacja nie może być swoim rodzicem
    CONSTRAINT storage_locations_not_own_parent CHECK (parent_id <> id),
    -- tylko magazyn jest korzeniem drzewa; regał, półka i pudło muszą mieć rodzica
    CONSTRAINT storage_locations_root_is_warehouse CHECK ((type = 'MAGAZYN') = (parent_id IS NULL))
);

CREATE TABLE jrwa_categories (
    id                UUID         NOT NULL PRIMARY KEY,
    parent_id         UUID         NULL,
    symbol            VARCHAR(20)  NOT NULL UNIQUE,
    name              VARCHAR(255) NOT NULL,
    archival_category VARCHAR(2)   NULL CHECK (archival_category IN ('A', 'B', 'BE', 'Bc')),
    retention_years   INTEGER      NULL CHECK (retention_years > 0),
    is_active         BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at        TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at        TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT jrwa_categories_not_own_parent CHECK (parent_id <> id),
    -- kategoria A i klasy bez kategorii nie mają okresu przechowywania, kategorie B, BE, Bc muszą go mieć
    CONSTRAINT jrwa_categories_retention_matches_category CHECK (
        (archival_category IN ('B', 'BE', 'Bc') AND retention_years IS NOT NULL)
        OR ((archival_category IS NULL OR archival_category = 'A') AND retention_years IS NULL))
);

-- ORGANIZATION & PERSONEL

CREATE TABLE departments (
    id          UUID         NOT NULL PRIMARY KEY,
    code        VARCHAR(20)  NOT NULL UNIQUE,
    name        VARCHAR(255) NOT NULL,
    is_active   BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE users (
    id             UUID         NOT NULL PRIMARY KEY,
    department_id  UUID         NOT NULL,
    username       VARCHAR(50)  NOT NULL UNIQUE,
    email          VARCHAR(255) NOT NULL UNIQUE,
    password_hash  VARCHAR(255) NULL,          -- NULL po anonimizacji konta (WF.26)
    first_name     VARCHAR(100) NOT NULL,
    last_name      VARCHAR(100) NOT NULL,
    role           VARCHAR(20)  NOT NULL CHECK (role IN ('PRACOWNIK', 'KIEROWNIK', 'ARCHIWISTA', 'KOMISJA', 'ADMIN')),
    is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at     TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- aktywne konto musi mieć hasło
    CONSTRAINT users_active_has_password CHECK (NOT is_active OR password_hash IS NOT NULL)
);

-- DOCUMENTS

CREATE TABLE documents (
    id                   UUID         NOT NULL PRIMARY KEY,
    storage_location_id  UUID         NULL,
    jrwa_category_id     UUID         NOT NULL,
    department_id        UUID         NOT NULL,
    created_by           UUID         NOT NULL,
    barcode              VARCHAR(64)  NOT NULL UNIQUE,
    reference_number     VARCHAR(100) NOT NULL,
    title                VARCHAR(255) NOT NULL,
    sender               VARCHAR(255) NULL,
    recipient            VARCHAR(255) NULL,
    date_from            DATE         NOT NULL,
    date_to              DATE         NULL,
    closed_at            DATE         NULL,
    status               VARCHAR(20)  NOT NULL CHECK (status IN ('W_PRZYGOTOWANIU', 'PRZEKAZANY', 'ZARCHIWIZOWANY', 'WYPOZYCZONY', 'ZNISZCZONY')),
    metadata             JSONB        NULL,
    created_at           TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at           TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT documents_date_to_after_date_from   CHECK (date_to IS NULL OR date_to >= date_from),
    CONSTRAINT documents_closed_at_after_date_from CHECK (closed_at IS NULL OR closed_at >= date_from)
);

CREATE TABLE document_files (
    id           UUID         NOT NULL PRIMARY KEY,
    document_id  UUID         NOT NULL UNIQUE,   -- UNIQUE = relacja 1:1 z documents
    file_path    VARCHAR(500) NOT NULL,
    mime_type    VARCHAR(100) NOT NULL,
    ocr_text     TEXT         NULL,
    created_at   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ARCHIVE OPERATIONS

-- Jeden typ obiektu dla spisu zdawczo-odbiorczego i protokołu brakowania
CREATE TABLE protocols (
    id           UUID         NOT NULL PRIMARY KEY,
    type         VARCHAR(20)  NOT NULL CHECK (type IN ('PRZEKAZANIE', 'BRAKOWANIE')),
    number       VARCHAR(50)  NOT NULL UNIQUE,
    created_by   UUID         NOT NULL,
    approved_by  UUID         NULL,
    status       VARCHAR(20)  NOT NULL CHECK (status IN ('SZKIC', 'WYSLANY', 'ZATWIERDZONY', 'ODRZUCONY')),
    approved_at  TIMESTAMP    NULL,
    notes        TEXT         NULL,
    created_at   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Tabela łącząca n:n (dokument może trafić do spisu, a później do protokołu brakowania).
CREATE TABLE protocol_items (
    protocol_id  UUID NOT NULL,
    document_id  UUID NOT NULL,
    PRIMARY KEY (protocol_id, document_id)
);

CREATE TABLE loans (
    id           UUID         NOT NULL PRIMARY KEY,
    document_id  UUID         NOT NULL,
    user_id      UUID         NOT NULL,
    approved_by  UUID         NULL,
    loan_type    VARCHAR(20)  NOT NULL CHECK (loan_type IN ('FIZYCZNE', 'CYFROWE')),
    status       VARCHAR(20)  NOT NULL CHECK (status IN ('WNIOSEK', 'ZATWIERDZONE', 'ODRZUCONE', 'WYDANE', 'ZWROCONE')),
    loaned_at    TIMESTAMP    NULL,
    due_date     TIMESTAMP    NULL,
    returned_at  TIMESTAMP    NULL,
    created_at   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT loans_due_date_after_loaned_at CHECK (due_date IS NULL OR loaned_at IS NULL OR due_date >= loaned_at),
    CONSTRAINT loans_returned_after_loaned    CHECK (returned_at IS NULL OR (loaned_at IS NOT NULL AND returned_at >= loaned_at))
);

-- AUDIT INFORMATION

CREATE TABLE audit_logs (
    id          BIGSERIAL    NOT NULL PRIMARY KEY,
    user_id     UUID         NULL,
    action      VARCHAR(10)  NOT NULL CHECK (action IN ('INSERT', 'UPDATE', 'DELETE', 'VIEW')),
    table_name  VARCHAR(63)  NOT NULL,
    record_id   UUID         NOT NULL,
    old_data    JSONB        NULL,
    new_data    JSONB        NULL,
    ip_address  INET         NULL,
    created_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- FOREIGN KEYS

ALTER TABLE storage_locations ADD CONSTRAINT storage_locations_parent_id_foreign
    FOREIGN KEY (parent_id) REFERENCES storage_locations (id);
ALTER TABLE jrwa_categories ADD CONSTRAINT jrwa_categories_parent_id_foreign
    FOREIGN KEY (parent_id) REFERENCES jrwa_categories (id);

ALTER TABLE users ADD CONSTRAINT users_department_id_foreign
    FOREIGN KEY (department_id) REFERENCES departments (id);

ALTER TABLE documents ADD CONSTRAINT documents_storage_location_id_foreign
    FOREIGN KEY (storage_location_id) REFERENCES storage_locations (id);
ALTER TABLE documents ADD CONSTRAINT documents_jrwa_category_id_foreign
    FOREIGN KEY (jrwa_category_id) REFERENCES jrwa_categories (id);
ALTER TABLE documents ADD CONSTRAINT documents_department_id_foreign
    FOREIGN KEY (department_id) REFERENCES departments (id);
ALTER TABLE documents ADD CONSTRAINT documents_created_by_foreign
    FOREIGN KEY (created_by) REFERENCES users (id);

ALTER TABLE document_files ADD CONSTRAINT document_files_document_id_foreign
    FOREIGN KEY (document_id) REFERENCES documents (id);

ALTER TABLE protocols ADD CONSTRAINT protocols_created_by_foreign
    FOREIGN KEY (created_by) REFERENCES users (id);
ALTER TABLE protocols ADD CONSTRAINT protocols_approved_by_foreign
    FOREIGN KEY (approved_by) REFERENCES users (id);

ALTER TABLE protocol_items ADD CONSTRAINT protocol_items_protocol_id_foreign
    FOREIGN KEY (protocol_id) REFERENCES protocols (id);
ALTER TABLE protocol_items ADD CONSTRAINT protocol_items_document_id_foreign
    FOREIGN KEY (document_id) REFERENCES documents (id);

ALTER TABLE loans ADD CONSTRAINT loans_document_id_foreign
    FOREIGN KEY (document_id) REFERENCES documents (id);
ALTER TABLE loans ADD CONSTRAINT loans_user_id_foreign
    FOREIGN KEY (user_id) REFERENCES users (id);
ALTER TABLE loans ADD CONSTRAINT loans_approved_by_foreign
    FOREIGN KEY (approved_by) REFERENCES users (id);

ALTER TABLE audit_logs ADD CONSTRAINT audit_logs_user_id_foreign
    FOREIGN KEY (user_id) REFERENCES users (id);

-- INDEXES
-- Klucze główne i kolumny UNIQUE mają indeksy automatycznie

-- kolumny kluczy obcych używane w złączeniach
CREATE INDEX idx_documents_storage_location_id ON documents (storage_location_id);
CREATE INDEX idx_documents_jrwa_category_id    ON documents (jrwa_category_id);
CREATE INDEX idx_documents_department_id       ON documents (department_id);
CREATE INDEX idx_documents_created_by          ON documents (created_by);
CREATE INDEX idx_users_department_id           ON users (department_id);
CREATE INDEX idx_storage_locations_parent_id   ON storage_locations (parent_id);
CREATE INDEX idx_jrwa_categories_parent_id     ON jrwa_categories (parent_id);
CREATE INDEX idx_protocol_items_document_id    ON protocol_items (document_id);
CREATE INDEX idx_loans_document_id             ON loans (document_id);
CREATE INDEX idx_loans_user_id                 ON loans (user_id);
CREATE INDEX idx_audit_logs_user_id            ON audit_logs (user_id);

-- kolumny używane w filtrach
CREATE INDEX idx_documents_status ON documents (status);
CREATE INDEX idx_loans_status     ON loans (status);

-- historia dokumentu w dzienniku (T12)
CREATE INDEX idx_audit_logs_record_id ON audit_logs (record_id);

-- wyszukiwanie pełnotekstowe w tekście OCR (T11, WB.18);
-- wyrażenie musi być identyczne jak w zapytaniu, inaczej indeks nie zostanie użyty
CREATE INDEX idx_document_files_ocr_fts ON document_files
    USING gin (to_tsvector('simple', coalesce(ocr_text, '')));
