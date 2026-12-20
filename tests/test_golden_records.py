from itertools import permutations

import pytest

from app.main import app
from tests.conftest import auth
from tests.test_imports import DATA, PAGES, load_pages, member, page, post, rows, total

GOLDEN = (
    "SELECT primary_mbr_id, first_name, last_name, care_manager, risk_level, phone,"
    " last_contact_at, outreach_consent, enrollment_status FROM golden_records ORDER BY 1"
)
GAPS = (
    "SELECT primary_mbr_id, measure, status FROM member_gaps"
    " JOIN golden_records g ON g.id = golden_record_id ORDER BY 1, 2"
)


def golden(mbr_id, columns="*"):
    (row,) = rows(
        f"SELECT {columns} FROM golden_records WHERE id ="
        f" (SELECT golden_record_id FROM member_ids WHERE mbr_id = '{mbr_id}')"
    )
    return row


def decide(api, a, b, decision):
    body = {"mbr_id_a": a, "mbr_id_b": b, "decision": decision, "decided_by": "reviewer-1"}
    return api.post("/v1/merge-reviews/decisions", json=body, headers=auth()).status_code


def test_harborview_export(api):
    load_pages(api)
    assert total("golden_records") == 112
    assert total("member_ids") == 115
    assert rows("SELECT primary_mbr_id, mbr_id, action FROM merge_history ORDER BY 1") == [
        ("SYN-M-072028", "SYN-M-338089", "merged"),
        ("SYN-M-184987", "SYN-M-964374", "merged"),
        ("SYN-M-269354", "SYN-M-604468", "merged"),
    ]
    assert rows("SELECT mbr_id_a, mbr_id_b, reason, status FROM merge_reviews") == [
        ("SYN-M-937510", "SYN-M-939797", "birth year differs", "pending")
    ]
    revoked = "SELECT count(*) FROM golden_records WHERE outreach_consent = 'revoked'"
    assert rows(revoked) == [(13,)]


def test_harborview_ties(api):
    load_pages(api)
    # Same contact time: lowest ID wins and the open gaps are pooled.
    assert golden("SYN-M-338089", "first_name, care_manager") == ("Francisco", "Huang J.")
    gaps = "SELECT measure, status FROM member_gaps WHERE golden_record_id = %d ORDER BY 1"
    assert rows(gaps % golden("SYN-M-338089", "id")) == [("CBP", "open"), ("COL-E", "open")]
    # Neither contacted: the active record beats the pending one.
    assert golden("SYN-M-604468", "first_name, enrollment_status") == ("Raymond", "active")


def test_file_order_does_not_matter(api):
    results = []
    for order in permutations(PAGES):
        with_order = [post(api, (DATA / name).read_bytes()) for name in order]
        assert all(r.status_code == 201 for r in with_order)
        results.append((rows(GOLDEN), rows(GAPS)))
        with app.state.pool.connection() as conn:
            conn.execute("TRUNCATE file_imports CASCADE")
            conn.execute("TRUNCATE golden_records, merge_reviews, merge_history CASCADE")
    assert all(r == results[0] for r in results)


def test_replay_leaves_every_table_untouched(api):
    load_pages(api)
    tables = ("golden_records", "member_ids", "member_gaps", "merge_reviews", "merge_history")
    before = [rows(f"SELECT * FROM {t} ORDER BY id") for t in tables]
    load_pages(api)
    assert [rows(f"SELECT * FROM {t} ORDER BY id") for t in tables] == before


NEW = member(mbr_id="T-9", first_name="Tess", last_contact_at="2026-11-20T10:00:00Z", risk_level="Low")
OLD = member(mbr_id="T-1", last_contact_at="2026-11-01T10:00:00Z", open_gaps=["CBP", "COL-E"])


@pytest.mark.parametrize("files", [[NEW, OLD], [OLD, NEW]])
def test_latest_contact_wins_whatever_arrives_last(api, files):
    for record in files:
        post(api, page(record))
    assert golden("T-1", "primary_mbr_id, first_name, risk_level") == ("T-1", "Tess", "Low")
    assert golden("T-9") == golden("T-1")
    assert rows(GAPS) == [("T-1", "CBP", "open"), ("T-1", "COL-E", "closed")]


def test_late_older_version_does_not_overwrite(api):
    post(api, page(member(risk_level="Low", last_contact_at="2026-12-01T10:00:00Z")))
    post(api, page(member(risk_level="High"), snapshot="2026-11-05"))
    assert golden("T-1", "risk_level") == ("Low",)


@pytest.mark.parametrize("first, second", [("granted", "revoked"), ("revoked", "granted")])
def test_same_dates_the_version_received_last_wins(api, first, second):
    original = page(member(outreach_consent=first, risk_level="High"))
    post(api, original)
    post(api, page(member(outreach_consent=second, risk_level="Low")))
    assert golden("T-1", "outreach_consent, risk_level") == (second, "Low")
    post(api, original)  # a replay is not a newer version
    assert golden("T-1", "outreach_consent, risk_level") == (second, "Low")


@pytest.mark.parametrize("field, value", [("outreach_consent", "revoked"), ("enrollment_status", "deceased")])
def test_do_not_contact_on_any_record_applies_to_the_person(api, field, value):
    post(api, page(OLD | {field: value}, NEW))
    assert golden("T-9", field) == (value,)


def test_opt_out_in_a_newer_snapshot_counts_even_with_an_older_contact_date(api):
    post(api, page(member(last_contact_at="2026-12-01T10:00:00Z")))
    opted_out = member(last_contact_at=None, outreach_consent="revoked")
    post(api, page(opted_out, snapshot="2026-12-17"))
    assert golden("T-1", "outreach_consent") == ("revoked",)


def test_consent_given_again_later_is_respected(api):
    post(api, page(member(outreach_consent="revoked")))
    post(api, page(member(outreach_consent="granted"), snapshot="2026-12-17"))
    assert golden("T-1", "outreach_consent") == ("granted",)


@pytest.mark.parametrize(
    "other, people, reviews",
    [
        (member(mbr_id="T-2", first_name="Someone"), 1, 0),  # all three match
        (member(mbr_id="T-2", phone="N/A"), 2, 1),
        (member(mbr_id="T-2", birth_year=1961), 2, 1),
        (member(mbr_id="T-2", last_name="Married"), 2, 1),
        (member(mbr_id="T-2", first_name="Someone", birth_year=1961), 2, 0),
        (member(mbr_id="T-2", birth_year=1961, last_name="Other"), 2, 0),
    ],
)
def test_merge_or_review(api, other, people, reviews):
    post(api, page(member(), other))
    assert (total("golden_records"), total("merge_reviews")) == (people, reviews)


def test_two_unusable_phones_are_not_a_match(api):
    post(api, page(member(phone="N/A"), member(mbr_id="T-2", phone="N/A")))
    assert (total("golden_records"), total("merge_reviews")) == (2, 1)


def test_reviewer_can_merge_then_undo(api):
    load_pages(api)
    a, b = "SYN-M-937510", "SYN-M-939797"
    before = rows(GOLDEN)
    pending = api.get("/v1/merge-reviews", headers=auth()).json()["reviews"]
    assert [r["mbr_ids"] for r in pending] == [[a, b]]

    assert decide(api, b, a, "same_person") == 200
    assert total("golden_records") == 111
    assert golden(a) == golden(b)

    assert decide(api, a, b, "different_people") == 200
    assert rows(GOLDEN) == before
    load_pages(api)
    assert rows(GOLDEN) == before
    actions = f"SELECT action, reason FROM merge_history WHERE mbr_id = '{b}' ORDER BY id"
    assert rows(actions) == [("merged", "review decision"), ("split", "review decision")]


def test_automatic_merge_can_be_undone(api):
    load_pages(api)
    assert decide(api, "SYN-M-072028", "SYN-M-338089", "different_people") == 200
    load_pages(api)
    assert total("golden_records") == 113
    assert golden("SYN-M-338089", "first_name") == ("Paco",)


def test_bad_decisions_are_refused(api):
    records = [member(mbr_id=f"T-{n}", phone="N/A", birth_year=1950 + n) for n in (1, 2, 3)]
    post(api, page(*records))
    assert decide(api, "T-1", "T-99", "same_person") == 404
    assert decide(api, "T-1", "T-1", "same_person") == 422
    assert decide(api, "T-1", "T-2", "same_person") == 200
    assert decide(api, "T-2", "T-3", "different_people") == 200
    assert decide(api, "T-1", "T-3", "same_person") == 409
    assert total("golden_records") == 2
