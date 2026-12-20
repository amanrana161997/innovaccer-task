CREATE TABLE golden_records (
    id                   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id            bigint NOT NULL REFERENCES tenants,
    primary_mbr_id       text NOT NULL,
    first_name           text,
    last_name            text NOT NULL,
    sex                  text,
    birth_year           int NOT NULL,
    phone                text,
    preferred_language   text,
    care_manager         text,
    risk_level           text NOT NULL,
    last_contact_at      timestamptz,
    last_contact_outcome text,
    outreach_consent     text NOT NULL,
    enrollment_status    text NOT NULL,
    created_at           timestamptz NOT NULL DEFAULT now(),
    updated_at           timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, primary_mbr_id),
    UNIQUE (tenant_id, id)
);
CREATE INDEX golden_records_care_manager_idx ON golden_records (tenant_id, care_manager);

-- Every ID a plan has ever used for a member, pointing at the merged record.
CREATE TABLE member_ids (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id        bigint NOT NULL REFERENCES tenants,
    mbr_id           text NOT NULL,
    golden_record_id bigint NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, mbr_id),
    FOREIGN KEY (tenant_id, golden_record_id) REFERENCES golden_records (tenant_id, id)
);
CREATE INDEX member_ids_golden_record_idx ON member_ids (tenant_id, golden_record_id);

CREATE TABLE member_gaps (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id        bigint NOT NULL REFERENCES tenants,
    golden_record_id bigint NOT NULL,
    measure          text NOT NULL,
    status           text NOT NULL CHECK (status IN ('open', 'closed')),
    closed_on        date,
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, golden_record_id, measure),
    CHECK ((status = 'closed') = (closed_on IS NOT NULL)),
    FOREIGN KEY (tenant_id, golden_record_id) REFERENCES golden_records (tenant_id, id)
        ON DELETE CASCADE
);
CREATE INDEX member_gaps_filter_idx ON member_gaps (tenant_id, measure, status);

CREATE TABLE merge_reviews (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id  bigint NOT NULL REFERENCES tenants,
    mbr_id_a   text NOT NULL,
    mbr_id_b   text NOT NULL,
    reason     text NOT NULL,
    status     text NOT NULL CHECK (status IN ('pending', 'same_person', 'different_people')),
    decided_by text,
    decided_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, mbr_id_a, mbr_id_b),
    CHECK (mbr_id_a < mbr_id_b)
);

CREATE TABLE merge_history (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id      bigint NOT NULL REFERENCES tenants,
    primary_mbr_id text NOT NULL,
    mbr_id         text NOT NULL,
    action         text NOT NULL CHECK (action IN ('merged', 'split')),
    reason         text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now()
);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['golden_records', 'member_ids', 'member_gaps', 'merge_reviews', 'merge_history'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I
             USING (tenant_id = nullif(current_setting(''app.tenant_id'', true), '''')::bigint)
             WITH CHECK (tenant_id = nullif(current_setting(''app.tenant_id'', true), '''')::bigint)', t);
    END LOOP;
END $$;
