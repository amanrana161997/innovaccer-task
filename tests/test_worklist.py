import json
from datetime import date

import pytest

from tests.conftest import auth
from tests.test_claims import post_claims
from tests.test_imports import DATA, PAGES, load_pages, member, page, post

TIERS = {"Low": 1, "Moderate": 2, "High": 3, "Very High": 4}


@pytest.fixture(autouse=True)
def fixed_date(monkeypatch):
    monkeypatch.setattr("app.api.worklist.today", lambda: date(2026, 12, 20))


def worklist(api, tenant="harborview", **params):
    params = {"care_manager": "Brooks T.", "limit": 200} | params
    return api.get("/v1/worklist", params=params, headers=auth(tenant)).json()


def one(api, **changes):
    post(api, page(member(**changes)))
    return worklist(api)["members"]


def test_harborview_worklist(api):
    load_pages(api)
    post_claims(api, raw=(DATA / "recent_claims.json").read_bytes())
    managers = ("Brooks T.", "Farouk S.", "Gomez L.", "Huang J.", "Ito M.", "Jackson D.")
    lists = {m: worklist(api, care_manager=m)["members"] for m in managers}
    items = [item for found in lists.values() for item in found]
    assert len(items) == len({i["mbr_id"] for i in items}) == 98

    exported = {r["mbr_id"]: r for p in PAGES for r in json.loads((DATA / p).read_text())["data"]}
    for item in items:
        record = exported[item["mbr_id"]]
        assert record["outreach_consent"] != "revoked"
        contacted = record["last_contact_at"]
        days = (date(2026, 12, 20) - date.fromisoformat(contacted[:10])).days if contacted else 999
        expected = TIERS[record["risk_level"]] * len(item["open_gaps"]) + min(days // 7, 12)
        assert item["priority"] == expected
    for manager, found in lists.items():
        assert {i["care_manager"] for i in found} == {manager}
        priorities = [i["priority"] for i in found]
        assert priorities == sorted(priorities, reverse=True)
    assert worklist(api, tenant="otherplan")["members"] == []


@pytest.mark.parametrize(
    "contacted, weeks",
    [(None, 12), ("2026-12-10T23:59:00Z", 1), ("2026-12-06T10:00:00Z", 2), ("2026-01-01T10:00:00Z", 12)],
)
def test_priority_formula(api, contacted, weeks):
    (item,) = one(api, risk_level="Very High", open_gaps=["CBP", "COL-E"], last_contact_at=contacted)
    assert item["priority"] == 4 * 2 + weeks
    assert item["priority_parts"] == {"risk_tier": 4, "open_gaps": 2, "weeks_since_contact": weeks}


@pytest.mark.parametrize(
    "changes", [{"outreach_consent": "revoked"}, {"enrollment_status": "deceased"}, {"open_gaps": []}]
)
def test_left_off_the_list(api, changes):
    assert one(api, **changes) == []


@pytest.mark.parametrize(
    "changes, warning",
    [
        ({"outreach_consent": "unknown"}, "ask_for_consent_first"),
        ({"enrollment_status": "pending"}, "enrollment_pending"),
        ({"phone": "N/A"}, "no_usable_phone"),
        ({"last_contact_outcome": "wrong_number"}, "last_call_was_wrong_number"),
    ],
)
def test_warnings(api, changes, warning):
    (item,) = one(api, **changes)
    assert item["warnings"] == [warning]


def test_possible_duplicates_carry_a_warning(api):
    post(api, page(member(), member(mbr_id="T-2", birth_year=1961)))
    warnings = [i["warnings"] for i in worklist(api)["members"]]
    assert warnings == [["possible_duplicate_under_review"]] * 2


def test_care_manager_is_required(api):
    assert api.get("/v1/worklist", headers=auth()).status_code == 422


def test_ties_and_paging(api):
    same = {"last_contact_at": None, "phone": "N/A"}
    post(api, page(
        member(mbr_id="T-1", last_name="A", risk_level="Moderate", open_gaps=["CBP", "COL-E"], **same),
        member(mbr_id="T-2", last_name="B", risk_level="Very High", **same),
        member(mbr_id="T-3", last_name="C", risk_level="Very High", **same),
    ))
    first = worklist(api, limit=2)
    assert [i["mbr_id"] for i in first["members"]] == ["T-2", "T-3"]
    rest = worklist(api, limit=2, offset=first["next_offset"])
    assert ([i["mbr_id"] for i in rest["members"]], rest["next_offset"]) == (["T-1"], None)


def test_measure_filter_keeps_the_full_priority(api):
    post(api, page(member(open_gaps=["CBP", "COL-E"], last_contact_at=None)))
    assert worklist(api, measure="COL-E")["members"][0]["priority"] == 3 * 2 + 12
    assert worklist(api, measure="FLU")["members"] == []
