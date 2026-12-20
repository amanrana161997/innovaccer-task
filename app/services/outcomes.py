from datetime import datetime

from psycopg.rows import dict_row

from app.db.pool import tenant_tx
from app.services.golden_records import lock_tenant, refresh_contact
from app.services.imports import content_hash


class UnknownMember(Exception):
    pass


class KeyReused(Exception):
    pass


def record_outcome(
    pool,
    tenant_id: int,
    key: str,
    mbr_id: str,
    outcome: str,
    contacted_at: datetime,
    recorded_by: str,
) -> tuple[dict, bool]:
    """Save a call result. Returns it and whether it is new (False for a retry)."""
    request_hash = content_hash([mbr_id, outcome, contacted_at.timestamp(), recorded_by])
    with tenant_tx(pool, tenant_id) as conn:
        lock_tenant(conn, tenant_id)
        existing = find_by_key(conn, tenant_id, key)
        if existing:
            if existing.pop("request_hash") != request_hash:
                raise KeyReused
            return existing, False

        person = conn.execute(
            "SELECT golden_record_id FROM member_ids WHERE tenant_id = %s AND mbr_id = %s",
            (tenant_id, mbr_id),
        ).fetchone()
        if person is None:
            raise UnknownMember
        conn.execute(
            "INSERT INTO outreach_outcomes (tenant_id, idempotency_key, request_hash, mbr_id,"
            " outcome, contacted_at, recorded_by)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (tenant_id, key, request_hash, mbr_id, outcome, contacted_at, recorded_by),
        )
        refresh_contact(conn, tenant_id, person[0])
        saved = find_by_key(conn, tenant_id, key)
        del saved["request_hash"]
        return saved, True


def find_by_key(conn, tenant_id, key) -> dict | None:
    return conn.cursor(row_factory=dict_row).execute(
        "SELECT id, mbr_id, outcome, contacted_at, recorded_by, created_at, request_hash"
        " FROM outreach_outcomes WHERE tenant_id = %s AND idempotency_key = %s",
        (tenant_id, key),
    ).fetchone()
