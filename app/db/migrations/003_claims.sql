CREATE TABLE claims (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id      bigint NOT NULL REFERENCES tenants,
    file_import_id bigint NOT NULL,
    mbr_id         text NOT NULL,
    code           text NOT NULL,
    service_date   date NOT NULL,
    received_date  date NOT NULL,
    note           text,
    content_hash   text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, content_hash),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, file_import_id) REFERENCES file_imports (tenant_id, id)
);
CREATE INDEX claims_mbr_id_idx ON claims (tenant_id, mbr_id);

ALTER TABLE claims ENABLE ROW LEVEL SECURITY;
ALTER TABLE claims FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON claims
    USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::bigint)
    WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::bigint);

-- Closed gap: the claim that closed it. Open gap: a claim the plan already had
-- when it still reported the gap as open, so someone should check it.
ALTER TABLE member_gaps
    ADD COLUMN claim_id bigint,
    ADD FOREIGN KEY (tenant_id, claim_id) REFERENCES claims (tenant_id, id);
