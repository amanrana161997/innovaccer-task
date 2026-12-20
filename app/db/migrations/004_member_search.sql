-- A stored column, because row-level security stops Postgres using an index on lower(last_name).
ALTER TABLE golden_records
    ADD COLUMN last_name_search text GENERATED ALWAYS AS (lower(btrim(last_name))) STORED;

CREATE INDEX golden_records_last_name_idx ON golden_records (tenant_id, last_name_search);
CREATE INDEX golden_records_phone_idx ON golden_records (tenant_id, phone);
