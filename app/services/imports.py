import hashlib
import json
from datetime import date

from psycopg.types.json import Jsonb

from app.db.pool import tenant_tx
from app.services.golden_records import lock_tenant, rebuild
from app.services.validation import member_error, parse_timestamp


class InvalidFile(Exception):
    pass


def content_hash(value) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def import_members(pool, tenant_id: int, file_name: str, raw: bytes) -> dict:
    import_id = start_import(pool, tenant_id, "members", file_name, raw)
    try:
        records, snapshot_date = parse_member_page(raw)
        with tenant_tx(pool, tenant_id) as conn:
            lock_tenant(conn, tenant_id)
            counts = save_members(conn, tenant_id, import_id, records, snapshot_date)
            rebuild(conn, tenant_id)
            conn.execute(
                "UPDATE file_imports SET status = 'succeeded', counts = %s, finished_at = now()"
                " WHERE id = %s",
                (Jsonb(counts), import_id),
            )
    except Exception as exc:
        fail_import(pool, tenant_id, import_id, type(exc).__name__)
        raise
    return {"id": import_id, "file_name": file_name, "status": "succeeded", "counts": counts}


def start_import(pool, tenant_id: int, kind: str, file_name: str, raw: bytes) -> int:
    with tenant_tx(pool, tenant_id) as conn:
        return conn.execute(
            "INSERT INTO file_imports (tenant_id, kind, file_name, file_hash, status)"
            " VALUES (%s, %s, %s, %s, 'running') RETURNING id",
            (tenant_id, kind, file_name, hashlib.sha256(raw).hexdigest()),
        ).fetchone()[0]


def fail_import(pool, tenant_id: int, import_id: int, error: str):
    with tenant_tx(pool, tenant_id) as conn:
        conn.execute(
            "UPDATE file_imports SET status = 'failed', error = %s, finished_at = now()"
            " WHERE id = %s",
            (error, import_id),
        )


def parse_member_page(raw: bytes) -> tuple[list, date]:
    try:
        page = json.loads(raw)
        records = page["data"]
        snapshot_date = date.fromisoformat(page["snapshot_date"])
    except (ValueError, KeyError, TypeError) as exc:
        raise InvalidFile("expected JSON with snapshot_date and data") from exc
    if not isinstance(records, list):
        raise InvalidFile("data must be a list")
    return records, snapshot_date


def save_members(conn, tenant_id, import_id, records, snapshot_date) -> dict:
    counts = {"received": len(records), "new": 0, "duplicate": 0, "rejected": 0}
    for record in records:
        reason = member_error(record, snapshot_date)
        if reason:
            reject(conn, tenant_id, import_id, "members", reason, record)
            counts["rejected"] += 1
            continue

        last_contact = record.get("last_contact_at")
        inserted = conn.execute(
            "INSERT INTO source_records (tenant_id, file_import_id, mbr_id, content_hash,"
            " record_data, event_at, snapshot_date) VALUES (%s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (tenant_id, mbr_id, content_hash) DO NOTHING",
            (
                tenant_id,
                import_id,
                record["mbr_id"],
                # The snapshot date is part of the version, so a member who changes
                # and later changes back still gets a new row.
                content_hash([snapshot_date.isoformat(), record]),
                Jsonb(record),
                parse_timestamp(last_contact) if last_contact else None,
                snapshot_date,
            ),
        ).rowcount
        counts["new" if inserted else "duplicate"] += 1
    return counts


def reject(conn, tenant_id, import_id, kind, reason, record):
    conn.execute(
        "INSERT INTO rejected_records (tenant_id, file_import_id, kind, content_hash,"
        " reason, record_data) VALUES (%s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (tenant_id, kind, content_hash) DO NOTHING",
        (tenant_id, import_id, kind, content_hash(record), reason, Jsonb(record)),
    )
