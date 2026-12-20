import json

import pytest

from tests.conftest import auth
from tests.test_golden_records import decide
from tests.test_imports import DATA, load_pages, member, page, post, rows, total

GAPS = (
    "SELECT m.mbr_id, p.measure, p.status, p.closed_on::text, p.claim_id IS NOT NULL"
    " FROM member_gaps p JOIN member_ids m USING (golden_record_id) ORDER BY 1, 2"
)


def claim(**changes):
    return {
        "mbr_id": "T-1",
        "code": "CBP",
        "service_date": "2026-12-11",
        "received_date": "2026-12-13",
        "note": "closes_gap",
    } | changes


def post_claims(api, *claims, raw=None, tenant="harborview"):
    body = raw or json.dumps({"data": claims})
    return api.post("/v1/imports/claims?file_name=c.json", content=body, headers=auth(tenant))


def test_harborview_claims(api):
    load_pages(api)
    raw = (DATA / "recent_claims.json").read_bytes()
    assert post_claims(api, raw=raw).json()["counts"]["new"] == 8
    closed = [(row[0], row[1], row[3]) for row in rows(GAPS) if row[2] == "closed"]
    assert closed == [
        ("SYN-M-082060", "CBP", "2026-12-11"),
        ("SYN-M-294996", "CBP", "2026-12-12"),
        ("SYN-M-367310", "CBP", "2026-12-13"),
        ("SYN-M-849415", "CBP", "2026-12-13"),
    ]
    callable_members = (
        "SELECT count(DISTINCT g.id) FROM golden_records g"
        " JOIN member_gaps p ON p.golden_record_id = g.id AND p.status = 'open'"
        " WHERE outreach_consent <> 'revoked'"
    )
    assert rows(callable_members) == [(98,)]

    before = rows("SELECT * FROM member_gaps ORDER BY id")
    assert post_claims(api, raw=raw).json()["counts"]["duplicate"] == 8
    load_pages(api)
    assert rows("SELECT * FROM member_gaps ORDER BY id") == before
    assert total("claims") == 8


def test_claims_can_arrive_before_members(api):
    post_claims(api, claim())
    post(api, page(member()))
    assert rows(GAPS) == [("T-1", "CBP", "closed", "2026-12-11", True)]


def test_claim_on_a_duplicate_id_closes_the_persons_gap(api):
    post(api, page(member(), member(mbr_id="T-2", first_name="Tess")))
    post_claims(api, claim(mbr_id="T-2"))
    assert rows(GAPS) == [
        ("T-1", "CBP", "closed", "2026-12-11", True),
        ("T-2", "CBP", "closed", "2026-12-11", True),
    ]
    # After a split, only the person the claim belongs to keeps it.
    assert decide(api, "T-1", "T-2", "different_people") == 200
    assert [row[2] for row in rows(GAPS)] == ["open", "closed"]


@pytest.mark.parametrize(
    "changes, status, linked",
    [
        ({"note": "informational"}, "open", False),
        ({"code": "FLU"}, "open", False),
        ({"code": "COL-E"}, "open", False),
        ({"mbr_id": "UNKNOWN"}, "open", False),
        # done before the snapshot, but the plan only heard about it afterwards
        ({"service_date": "2026-12-03", "received_date": "2026-12-11"}, "closed", True),
        # the plan already had this claim and still reported the gap as open
        ({"service_date": "2026-12-03", "received_date": "2026-12-10"}, "open", True),
    ],
)
def test_which_claims_close_a_gap(api, changes, status, linked):
    post(api, page(member()))
    post_claims(api, claim(**changes))
    ((_, _, actual_status, _, actual_linked),) = rows(GAPS)
    assert (actual_status, actual_linked) == (status, linked)


@pytest.mark.parametrize(
    "bad, reason",
    [
        (claim(mbr_id=None), "missing mbr_id"),
        (claim(code=""), "missing code"),
        (claim(service_date="soon"), "invalid service_date"),
        (claim(received_date=None), "invalid received_date"),
        (claim(service_date="2026-12-14"), "service_date is after received_date"),
        (claim(note=1), "invalid note"),
        (None, "record is not an object"),
    ],
)
def test_bad_claim_is_set_aside(api, bad, reason):
    counts = post_claims(api, bad, claim()).json()["counts"]
    assert (counts["new"], counts["rejected"]) == (1, 1)
    assert rows("SELECT kind, reason FROM rejected_records") == [("claims", reason)]


def test_claims_stay_inside_their_tenant(api):
    post(api, page(member()))
    post_claims(api, claim(), tenant="otherplan")
    assert rows(GAPS) == [("T-1", "CBP", "open", None, False)]
    assert total("claims", 1) == 0
