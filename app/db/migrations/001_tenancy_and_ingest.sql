CREATE TABLE tenants (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_name text NOT NULL UNIQUE,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- No row-level security here: this is read before the tenant is known.
CREATE TABLE api_tokens (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id  bigint NOT NULL REFERENCES tenants,
    token_hash text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE file_imports (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id   bigint NOT NULL REFERENCES tenants,
    kind        text NOT NULL CHECK (kind IN ('members', 'claims')),
    file_name   text NOT NULL,
    file_hash   text NOT NULL,
    status      text NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    counts      jsonb NOT NULL DEFAULT '{}',
    error       text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    UNIQUE (tenant_id, id)
);

-- One row per version of a source record. Replays conflict on the unique key.
CREATE TABLE source_records (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id      bigint NOT NULL REFERENCES tenants,
    file_import_id bigint NOT NULL,
    mbr_id         text NOT NULL,
    content_hash   text NOT NULL,
    record_data    jsonb NOT NULL,
    event_at       timestamptz,
    snapshot_date  date NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, mbr_id, content_hash),
    FOREIGN KEY (tenant_id, file_import_id) REFERENCES file_imports (tenant_id, id)
);

CREATE TABLE rejected_records (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id      bigint NOT NULL REFERENCES tenants,
    file_import_id bigint NOT NULL,
    kind           text NOT NULL,
    content_hash   text NOT NULL,
    reason         text NOT NULL,
    record_data    jsonb NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, kind, content_hash),
    FOREIGN KEY (tenant_id, file_import_id) REFERENCES file_imports (tenant_id, id)
);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['file_imports', 'source_records', 'rejected_records'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I
             USING (tenant_id = nullif(current_setting(''app.tenant_id'', true), '''')::bigint)
             WITH CHECK (tenant_id = nullif(current_setting(''app.tenant_id'', true), '''')::bigint)', t);
    END LOOP;
END $$;
