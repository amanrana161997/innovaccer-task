import json
from pathlib import Path

import pytest

from app.db.pool import tenant_tx
from app.main import app
from app.services import imports
from tests.conftest import auth

DATA = Path(__file__).parent.parent / "data" / "harborview"
PAGES = [f"members_page_{n}.json" for n in (1, 2, 3)]


def post(api, raw, name="f.json", tenant="harborview"):
    return api.post(
        "/v1/imports/members", params={"file_name": name}, content=raw, headers=auth(tenant)
    )


def load_pages(api, tenant="harborview"):
    return [post(api, (DATA / p).read_bytes(), p, tenant).json()["counts"] for p in PAGES]


def rows(sql, tenant_id=1):
    with tenant_tx(app.state.pool, tenant_id) as conn:
        return conn.execute(sql).fetchall()


def total(table, tenant_id=1):
    return rows(f"SELECT count(*) FROM {table}", tenant_id)[0][0]


def member(**changes):
    record = {
        "mbr_id": "T-1",
        "first_name": "Test",
        "last_name": "Person",
        "birth_year": 1960,
        "phone": "(201) 555-0100",
        "care_manager": "Brooks T.",
        "risk_level": "High",
        "open_gaps": ["CBP"],
        "last_contact_at": "2026-11-01T10:00:00Z",
        "outreach_consent": "granted",
        "enrollment_status": "active",
    }
    return record | changes


def page(*records, snapshot="2026-12-10"):
    return json.dumps({"snapshot_date": snapshot, "data": records})


def test_loading_the_export_twice_changes_nothing(api):
    first = load_pages(api)
    assert [c["new"] for c in first] == [50, 50, 15]
    before = rows("SELECT * FROM source_records ORDER BY id")
    assert len(before) == 115

    again = load_pages(api)
    assert [c["duplicate"] for c in again] == [50, 50, 15]
    assert sum(c["new"] for c in again) == 0
    assert rows("SELECT * FROM source_records ORDER BY id") == before
    assert total("rejected_records") == 0


def test_tenants_load_the_same_file_separately(api):
    load_pages(api)
    assert load_pages(api, "otherplan")[0]["new"] == 50
    assert total("source_records", 1) == total("source_records", 2) == 115


@pytest.mark.parametrize(
    "bad, reason",
    [
        (member(mbr_id=None), "missing mbr_id"),
        (member(last_name=" "), "missing last_name"),
        (member(birth_year=None), "missing birth_year"),
        (member(birth_year="1960"), "invalid birth_year"),
        (member(risk_level="Purple"), "unknown risk_level"),
        (member(outreach_consent=None), "unknown outreach_consent"),
        (member(enrollment_status=[]), "unknown enrollment_status"),
        (member(open_gaps="CBP"), "invalid open_gaps"),
        (member(last_contact_at="2026-99-99"), "invalid last_contact_at"),
        (member(last_contact_at="2026-11-01T10:00:00"), "invalid last_contact_at"),
        (member(last_contact_at="2027-06-01T00:00:00Z"), "last_contact_at is after the snapshot"),
        ("not a record", "record is not an object"),
    ],
)
def test_bad_record_is_set_aside_and_the_rest_is_saved(api, bad, reason):
    body = page(bad, member(mbr_id="T-2"))
    for _ in range(2):
        counts = post(api, body).json()["counts"]
        assert (counts["received"], counts["rejected"]) == (2, 1)
    assert rows("SELECT reason FROM rejected_records") == [(reason,)]
    assert total("source_records") == 1


@pytest.mark.parametrize("phone", ["N/A", "", None, "000-000-0000"])
def test_bad_phone_is_still_accepted(api, phone):
    assert post(api, page(member(phone=phone))).json()["counts"]["new"] == 1


def test_changed_record_is_kept_as_a_new_version(api):
    post(api, page(member()))
    post(api, page(member(risk_level="Low"), snapshot="2026-12-17"))
    # back to the original values in a later snapshot
    counts = post(api, page(member(), snapshot="2026-12-24")).json()["counts"]
    assert counts["new"] == 1
    assert total("source_records") == 3


@pytest.mark.parametrize("raw", [b"not json", b"[]", b'{"data": []}', b'{"snapshot_date": "2026-12-10", "data": {}}'])
def test_unreadable_file_is_logged_as_failed(api, raw):
    assert post(api, raw).status_code == 422
    assert rows("SELECT status, error FROM file_imports") == [("failed", "InvalidFile")]


def test_a_crash_midway_saves_nothing_and_a_retry_works(api, monkeypatch):
    body = page(member(), member(mbr_id="T-2", risk_level="Purple"))

    def crash(*args):
        raise RuntimeError("Person 555-0100")

    with monkeypatch.context() as m:
        m.setattr(imports, "reject", crash)
        response = post(api, body)
    assert response.status_code == 500 and "Person" not in response.text
    assert total("source_records") == 0
    assert rows("SELECT status, error FROM file_imports") == [("failed", "RuntimeError")]

    assert post(api, body).json()["counts"]["new"] == 1


def test_import_needs_a_token_and_a_sane_size(api):
    url = "/v1/imports/members?file_name=f.json"
    assert api.post(url, content=b"{}").status_code == 401
    assert api.post(url, content=b" " * (5 * 1024 * 1024 + 1), headers=auth()).status_code == 413
