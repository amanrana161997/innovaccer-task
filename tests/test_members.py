import pytest

from tests.conftest import auth
from tests.test_claims import claim, post_claims
from tests.test_imports import DATA, load_pages, member, page, post


@pytest.fixture
def loaded(api):
    load_pages(api)
    post_claims(api, raw=(DATA / "recent_claims.json").read_bytes())
    return api


def get(api, path, tenant="harborview", **params):
    return api.get(f"/v1/members{path}", params=params, headers=auth(tenant))


def search(api, tenant="harborview", **body):
    return api.post("/v1/members/search", json=body, headers=auth(tenant))


def ids(response):
    return [m["primary_mbr_id"] for m in response.json()["members"]]


def test_any_id_finds_the_same_person(loaded):
    francisco = get(loaded, "/SYN-M-072028").json()
    assert get(loaded, "/SYN-M-338089").json() == francisco
    assert francisco["mbr_ids"] == ["SYN-M-072028", "SYN-M-338089"]
    assert francisco["phone"] == "2015550137"
    assert francisco["gaps"] == [
        {"measure": "CBP", "status": "open", "closed_on": None},
        {"measure": "COL-E", "status": "open", "closed_on": None},
    ]


def test_unknown_member_and_other_tenant_look_the_same(loaded):
    missing = get(loaded, "/SYN-M-000000")
    other = get(loaded, "/SYN-M-072028", tenant="otherplan")
    assert missing.status_code == other.status_code == 404
    assert missing.json() == other.json()
    assert ids(get(loaded, "", tenant="otherplan")) == []
    assert ids(search(loaded, tenant="otherplan", last_name="Bautista")) == []


@pytest.mark.parametrize("change", [{"outreach_consent": "revoked"}, {"enrollment_status": "deceased"}])
def test_do_not_contact(api, change):
    post(api, page(member(), member(mbr_id="T-2", birth_year=1970, **change)))
    assert get(api, "/T-1").json()["do_not_contact"] is False
    assert get(api, "/T-2").json()["do_not_contact"] is True


def test_care_managers_cover_everyone_once(loaded):
    names = ["Brooks T.", "Farouk S.", "Gomez L.", "Huang J.", "Ito M.", "Jackson D."]
    found = [i for n in names for i in ids(get(loaded, "", care_manager=n, limit=200))]
    assert len(found) == len(set(found)) == 112
    # Paco was listed under Brooks T.; the merged record belongs to Huang J.
    assert "SYN-M-072028" in ids(get(loaded, "", care_manager="Huang J.", limit=200))


def test_gap_filters(loaded):
    def count(**filters):
        return len(ids(get(loaded, "", limit=200, **filters)))

    assert count(measure="CBP") == 89
    assert count(measure="CBP", gap_status="open") == 85
    assert count(measure="CBP", gap_status="closed") == 4
    assert count(measure="COL-E", gap_status="closed") == 0
    assert count(gap_status="open") == 111
    very_high = get(loaded, "", care_manager="Brooks T.", risk_level="Very High").json()["members"]
    assert {(m["care_manager"], m["risk_level"]) for m in very_high} == {("Brooks T.", "Very High")}


def test_pages_cover_everyone_once(loaded):
    seen, after = [], 0
    while after is not None:
        body = get(loaded, "", after=after, limit=50).json()
        seen += [m["id"] for m in body["members"]]
        after = body["next_after"]
    assert len(seen) == len(set(seen)) == 112


def test_search(loaded):
    assert ids(search(loaded, phone="201-555-0152")) == ["SYN-M-184987"]
    assert ids(search(loaded, last_name=" BAUTISTA ", first_name="francisco")) == ["SYN-M-072028"]
    assert ids(search(loaded, last_name="Bautista", first_name="Fran")) == []
    # five records, four people
    assert len(ids(search(loaded, last_name="Castellano"))) == 4
    assert ids(search(loaded, last_name="Nobody")) == []


@pytest.mark.parametrize(
    "body",
    [{}, {"first_name": "Ana"}, {"phone": "N/A"}, {"phone": "2015550152", "last_name": "Juarez"}],
)
def test_bad_search_is_refused(api, body):
    assert search(api, **body).status_code == 422


def test_bad_filters_are_refused(api):
    assert get(api, "", gap_status="maybe").status_code == 422
    assert get(api, "", limit=1000).status_code == 422
