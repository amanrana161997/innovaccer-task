-- Tied to the member ID, not the golden record, so outcomes survive a merge or split.
CREATE TABLE outreach_outcomes (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id       bigint NOT NULL REFERENCES tenants,
    idempotency_key text NOT NULL,
    request_hash    text NOT NULL,
    mbr_id          text NOT NULL,
    outcome         text NOT NULL
        CHECK (outcome IN ('reached', 'voicemail', 'no_answer', 'wrong_number')),
    contacted_at    timestamptz NOT NULL,
    recorded_by     text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, idempotency_key)
);
CREATE INDEX outreach_outcomes_mbr_id_idx ON outreach_outcomes (tenant_id, mbr_id);

ALTER TABLE outreach_outcomes ENABLE ROW LEVEL SECURITY;
ALTER TABLE outreach_outcomes FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON outreach_outcomes
    USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::bigint)
    WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::bigint);
