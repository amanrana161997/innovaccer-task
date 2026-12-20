"""Builds one golden record per person from the stored source records."""
from dataclasses import dataclass
from datetime import date, datetime, timezone

from app.services.matching import (
    MatchFields,
    find_unclear_pairs,
    group_records,
    normalize_name,
    normalize_phone,
)

COLUMNS = (
    "first_name",
    "last_name",
    "sex",
    "birth_year",
    "phone",
    "preferred_language",
    "care_manager",
    "risk_level",
    "last_contact_at",
    "last_contact_outcome",
    "outreach_consent",
    "enrollment_status",
)
NEVER = datetime.min.replace(tzinfo=timezone.utc)


@dataclass
class SourceRecord:
    id: int
    mbr_id: str
    data: dict
    event_at: datetime | None
    snapshot_date: date
    match: MatchFields

    @property
    def recency(self):
        return (self.event_at or NEVER, self.snapshot_date)


def lock_tenant(conn, tenant_id: int):
    """One import or review decision at a time per tenant."""
    conn.execute("SELECT pg_advisory_xact_lock(727002, %s::int)", (tenant_id,))


def rebuild(conn, tenant_id: int):
    """Recompute golden records and write only what changed.

    Working from all source records, not just the latest file, keeps the result
    the same whatever order files arrive in.
    """
    versions = load_versions(conn, tenant_id)
    current = {mbr_id: max(v, key=version_order) for mbr_id, v in versions.items()}
    same, different = load_decisions(conn, tenant_id)
    fields = [r.match for r in current.values()]
    groups = group_records(fields, same, different)

    golden = {}
    gaps = {}
    for group in groups:
        golden[group[0]] = merge_fields(group, current, versions)
        gaps[group[0]] = merge_gaps(group, current, versions)

    save_history(conn, tenant_id, groups, same, different)
    golden_ids = save_golden_records(conn, tenant_id, golden)
    save_member_ids(conn, tenant_id, groups, golden_ids)
    delete_stale_golden_records(conn, tenant_id, golden)
    save_gaps(conn, tenant_id, gaps, golden_ids)
    save_reviews(conn, tenant_id, find_unclear_pairs(fields, groups))


def version_order(record: SourceRecord):
    """Versions of one member ID. If the dates tie, the one received last wins."""
    return (*record.recency, record.id)


def load_versions(conn, tenant_id) -> dict[str, list[SourceRecord]]:
    versions = {}
    for row in conn.execute(
        "SELECT id, mbr_id, record_data, event_at, snapshot_date"
        " FROM source_records WHERE tenant_id = %s ORDER BY mbr_id",
        (tenant_id,),
    ):
        record_id, mbr_id, data, event_at, snapshot_date = row
        match = MatchFields(
            mbr_id=mbr_id,
            first_name=data.get("first_name") or "",
            last_name=normalize_name(data["last_name"]),
            birth_year=data["birth_year"],
            phone=normalize_phone(data.get("phone")),
        )
        versions.setdefault(mbr_id, []).append(
            SourceRecord(record_id, mbr_id, data, event_at, snapshot_date, match)
        )
    return versions


def load_decisions(conn, tenant_id) -> tuple[set, set]:
    same, different = set(), set()
    for a, b, status in conn.execute(
        "SELECT mbr_id_a, mbr_id_b, status FROM merge_reviews"
        " WHERE tenant_id = %s AND status <> 'pending'",
        (tenant_id,),
    ):
        (same if status == "same_person" else different).add((a, b))
    return same, different


def pick_winner(group, current) -> SourceRecord:
    """Latest event time wins, then newest snapshot, then active, then lowest ID."""
    latest = max(current[m].recency for m in group)
    tied = [current[m] for m in group if current[m].recency == latest]
    return min(tied, key=lambda r: (r.data["enrollment_status"] != "active", r.mbr_id))


def merge_fields(group, current, versions) -> tuple:
    winner = pick_winner(group, current)
    values = {column: winner.data.get(column) for column in COLUMNS}
    values["phone"] = winner.match.phone
    values["last_contact_at"] = winner.event_at

    # Opt-out and death on any record apply to the person, even if another is newer.
    latest = [current[m].data for m in group]
    latest += [max(versions[m], key=lambda r: (r.snapshot_date, r.id)).data for m in group]
    if any(d["outreach_consent"] == "revoked" for d in latest):
        values["outreach_consent"] = "revoked"
    if any(d["enrollment_status"] == "deceased" for d in latest):
        values["enrollment_status"] = "deceased"
    return tuple(values[column] for column in COLUMNS)


def merge_gaps(group, current, versions) -> dict[str, tuple]:
    """Measure -> (status, closed_on). Records tied for latest pool their open gaps."""
    winner = pick_winner(group, current)
    tied = [current[m] for m in group if current[m].recency == winner.recency]
    still_open = {gap for r in tied for gap in r.data["open_gaps"]}
    ever_open = {gap for m in group for r in versions[m] for gap in r.data["open_gaps"]}
    return {
        gap: ("open", None) if gap in still_open else ("closed", winner.snapshot_date)
        for gap in sorted(ever_open)
    }


def save_history(conn, tenant_id, groups, same, different):
    before = dict(
        conn.execute(
            "SELECT m.mbr_id, g.primary_mbr_id FROM member_ids m"
            " JOIN golden_records g ON g.tenant_id = m.tenant_id AND g.id = m.golden_record_id"
            " WHERE m.tenant_id = %s",
            (tenant_id,),
        ).fetchall()
    )
    after = {mbr_id: group[0] for group in groups for mbr_id in group}
    decided = {mbr_id for decision in same | different for mbr_id in decision}

    changes = []
    for mbr_id, primary in after.items():
        old = before.get(mbr_id, mbr_id)
        by_review = mbr_id in decided
        if after.get(old) != primary:
            reason = "review decision" if by_review else "match values changed"
            changes.append((old, mbr_id, "split", reason))
        if mbr_id != primary and before.get(primary, primary) != old:
            reason = "review decision" if by_review else "last name, birth year and phone match"
            changes.append((primary, mbr_id, "merged", reason))
    for change in changes:
        conn.execute(
            "INSERT INTO merge_history (tenant_id, primary_mbr_id, mbr_id, action, reason)"
            " VALUES (%s, %s, %s, %s, %s)",
            (tenant_id, *change),
        )


def save_golden_records(conn, tenant_id, golden) -> dict[str, int]:
    columns = ", ".join(COLUMNS)
    existing = {
        primary: (golden_id, tuple(values))
        for golden_id, primary, *values in conn.execute(
            f"SELECT id, primary_mbr_id, {columns} FROM golden_records WHERE tenant_id = %s",
            (tenant_id,),
        )
    }
    ids = {}
    for primary, values in golden.items():
        if primary not in existing:
            placeholders = ", ".join(["%s"] * (len(COLUMNS) + 2))
            ids[primary] = conn.execute(
                f"INSERT INTO golden_records (tenant_id, primary_mbr_id, {columns})"
                f" VALUES ({placeholders}) RETURNING id",
                (tenant_id, primary, *values),
            ).fetchone()[0]
            continue
        ids[primary], old_values = existing[primary]
        if old_values != values:
            assignments = ", ".join(f"{column} = %s" for column in COLUMNS)
            conn.execute(
                f"UPDATE golden_records SET {assignments}, updated_at = now()"
                " WHERE tenant_id = %s AND id = %s",
                (*values, tenant_id, ids[primary]),
            )
    return ids


def save_member_ids(conn, tenant_id, groups, golden_ids):
    existing = dict(
        conn.execute(
            "SELECT mbr_id, golden_record_id FROM member_ids WHERE tenant_id = %s", (tenant_id,)
        ).fetchall()
    )
    for group in groups:
        golden_id = golden_ids[group[0]]
        for mbr_id in group:
            if mbr_id not in existing:
                conn.execute(
                    "INSERT INTO member_ids (tenant_id, mbr_id, golden_record_id)"
                    " VALUES (%s, %s, %s)",
                    (tenant_id, mbr_id, golden_id),
                )
            elif existing[mbr_id] != golden_id:
                conn.execute(
                    "UPDATE member_ids SET golden_record_id = %s"
                    " WHERE tenant_id = %s AND mbr_id = %s",
                    (golden_id, tenant_id, mbr_id),
                )


def delete_stale_golden_records(conn, tenant_id, golden):
    conn.execute(
        "DELETE FROM golden_records WHERE tenant_id = %s AND primary_mbr_id <> ALL(%s)",
        (tenant_id, list(golden)),
    )


def save_gaps(conn, tenant_id, gaps, golden_ids):
    existing = {
        (golden_id, measure): (status, closed_on)
        for golden_id, measure, status, closed_on in conn.execute(
            "SELECT golden_record_id, measure, status, closed_on FROM member_gaps"
            " WHERE tenant_id = %s",
            (tenant_id,),
        )
    }
    wanted = {
        (golden_ids[primary], measure): state
        for primary, measures in gaps.items()
        for measure, state in measures.items()
    }
    for (golden_id, measure), (status, closed_on) in wanted.items():
        if (golden_id, measure) not in existing:
            conn.execute(
                "INSERT INTO member_gaps (tenant_id, golden_record_id, measure, status, closed_on)"
                " VALUES (%s, %s, %s, %s, %s)",
                (tenant_id, golden_id, measure, status, closed_on),
            )
        elif existing[golden_id, measure] != (status, closed_on):
            conn.execute(
                "UPDATE member_gaps SET status = %s, closed_on = %s"
                " WHERE tenant_id = %s AND golden_record_id = %s AND measure = %s",
                (status, closed_on, tenant_id, golden_id, measure),
            )
    for golden_id, measure in existing.keys() - wanted.keys():
        conn.execute(
            "DELETE FROM member_gaps"
            " WHERE tenant_id = %s AND golden_record_id = %s AND measure = %s",
            (tenant_id, golden_id, measure),
        )


def save_reviews(conn, tenant_id, unclear):
    existing = {
        (a, b): status
        for a, b, status in conn.execute(
            "SELECT mbr_id_a, mbr_id_b, status FROM merge_reviews WHERE tenant_id = %s",
            (tenant_id,),
        )
    }
    for (a, b), reason in sorted(unclear.items()):
        if (a, b) not in existing:
            conn.execute(
                "INSERT INTO merge_reviews (tenant_id, mbr_id_a, mbr_id_b, reason, status)"
                " VALUES (%s, %s, %s, %s, 'pending')",
                (tenant_id, a, b, reason),
            )
    for (a, b), status in existing.items():
        if status == "pending" and (a, b) not in unclear:
            conn.execute(
                "DELETE FROM merge_reviews"
                " WHERE tenant_id = %s AND mbr_id_a = %s AND mbr_id_b = %s",
                (tenant_id, a, b),
            )
