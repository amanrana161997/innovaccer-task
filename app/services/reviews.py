from psycopg.rows import dict_row

from app.db.pool import tenant_tx
from app.services.golden_records import lock_tenant, rebuild
from app.services.matching import pair


class UnknownMember(Exception):
    pass


class ConflictingDecision(Exception):
    pass


def list_reviews(pool, tenant_id: int, status: str) -> list[dict]:
    with tenant_tx(pool, tenant_id) as conn:
        rows = conn.execute(
            "SELECT id, mbr_id_a, mbr_id_b, reason, status, created_at FROM merge_reviews"
            " WHERE tenant_id = %s AND status = %s ORDER BY id",
            (tenant_id, status),
        ).fetchall()
    return [
        {"id": id, "mbr_ids": [a, b], "reason": reason, "status": status, "created_at": created_at}
        for id, a, b, reason, status, created_at in rows
    ]


def list_history(pool, tenant_id: int, limit: int) -> list[dict]:
    with tenant_tx(pool, tenant_id) as conn:
        return conn.cursor(row_factory=dict_row).execute(
            "SELECT id, primary_mbr_id, mbr_id, action, reason, created_at FROM merge_history"
            " WHERE tenant_id = %s ORDER BY id DESC LIMIT %s",
            (tenant_id, limit),
        ).fetchall()


def decide(pool, tenant_id: int, mbr_id_a: str, mbr_id_b: str, decision: str, decided_by: str):
    """Record a person's decision. Also works on a pair that merged automatically."""
    a, b = pair(mbr_id_a, mbr_id_b)
    with tenant_tx(pool, tenant_id) as conn:
        lock_tenant(conn, tenant_id)
        if len(golden_ids(conn, tenant_id, a, b)) != 2:
            raise UnknownMember
        conn.execute(
            "INSERT INTO merge_reviews (tenant_id, mbr_id_a, mbr_id_b, reason, status,"
            " decided_by, decided_at) VALUES (%s, %s, %s, 'raised by reviewer', %s, %s, now())"
            " ON CONFLICT (tenant_id, mbr_id_a, mbr_id_b) DO UPDATE"
            " SET status = EXCLUDED.status, decided_by = EXCLUDED.decided_by, decided_at = now()",
            (tenant_id, a, b, decision, decided_by),
        )
        rebuild(conn, tenant_id)
        merged = len(set(golden_ids(conn, tenant_id, a, b).values())) == 1
        if merged != (decision == "same_person"):
            raise ConflictingDecision


def golden_ids(conn, tenant_id, a, b) -> dict[str, int]:
    return dict(
        conn.execute(
            "SELECT mbr_id, golden_record_id FROM member_ids"
            " WHERE tenant_id = %s AND mbr_id IN (%s, %s)",
            (tenant_id, a, b),
        ).fetchall()
    )
