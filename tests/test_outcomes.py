import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import auth
from tests.test_golden_records import decide, golden
from tests.test_imports import load_pages, member, page, post, rows, total
from tests.test_worklist import fixed_date, worklist  # noqa: F401

CONTACT = "last_contact_outcome"


def record(api, key="key-00001", tenant="harborview", **changes):
    body = {
        "mbr_id": "T-1",
        "outcome": "reached",
        "contacted_at": "2026-12-18T10:00:00Z",
        "recorded_by": "Brooks T.",
    } | changes
    headers = auth(tenant) | ({"Idempotency-Key": key} if key else {})
    return api.post("/v1/outcomes", json=body, headers=headers)


def test_outcome_lowers_priority_and_survives_replay_and_restart(api):
    load_pages(api)
    (before,) = [i for i in worklist(api)["members"] if i["mbr_id"] == "SYN-M-696335"]
    assert before["priority_parts"]["weeks_since_contact"] == 12
    assert record(api, mbr_id="SYN-M-696335").status_code == 201
    load_pages(api)
    with TestClient(app) as restarted:
        (after,) = [i for i in worklist(restarted)["members"] if i["mbr_id"] == "SYN-M-696335"]
    assert after["priority_parts"]["weeks_since_contact"] == 0
    assert after["last_contact_outcome"] == "reached"


def test_retry_is_saved_once(api):
    post(api, page(member()))
    first, retry = record(api), record(api)
    assert (first.status_code, retry.status_code) == (201, 200)
    assert first.json() == retry.json()
    assert record(api, outcome="voicemail").status_code == 409
    assert total("outreach_outcomes") == 1


def test_tenants_can_use_the_same_key(api):
    post(api, page(member()))
    post(api, page(member()), tenant="otherplan")
    assert record(api).status_code == record(api, tenant="otherplan").status_code == 201


def test_late_entry_does_not_replace_a_newer_contact(api):
    post(api, page(member(last_contact_outcome="voicemail")))
    record(api, "key-newer", outcome="no_answer")
    record(api, "key-older", contacted_at="2026-12-15T10:00:00Z")
    assert golden("T-1", CONTACT) == ("no_answer",)
    record(api, "key-oldest", outcome="wrong_number", contacted_at="2026-10-01T10:00:00Z")
    assert golden("T-1", CONTACT) == ("no_answer",)


def test_outcome_on_a_duplicate_id_counts_for_the_person_and_follows_a_split(api):
    post(api, page(member(), member(mbr_id="T-2", first_name="Tess")))
    record(api, mbr_id="T-2")
    assert golden("T-1", CONTACT) == ("reached",)
    assert decide(api, "T-1", "T-2", "different_people") == 200
    assert golden("T-1", CONTACT) == (None,)
    assert golden("T-2", CONTACT) == ("reached",)


@pytest.mark.parametrize(
    "changes, status",
    [
        ({"mbr_id": "NOBODY"}, 404),
        ({"outcome": "maybe"}, 422),
        ({"contacted_at": "2026-12-18T10:00:00"}, 422),
        ({"contacted_at": "2999-01-01T00:00:00Z"}, 422),
        ({"recorded_by": " "}, 422),
        ({"key": None}, 422),
    ],
)
def test_bad_outcomes_are_refused(api, changes, status):
    post(api, page(member()))
    assert record(api, **changes).status_code == status
    assert rows("SELECT * FROM outreach_outcomes") == []


def test_other_tenant_cannot_record_for_our_member(api):
    post(api, page(member()))
    assert record(api, tenant="otherplan").status_code == 404
