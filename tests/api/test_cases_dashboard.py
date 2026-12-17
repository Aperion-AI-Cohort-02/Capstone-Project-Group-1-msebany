"""Dashboard data (P-37): masked member names, route/risk filters, sorting and GET /cases/kpis."""

import pytest

from priorauth.service.cases import mask_member_name

from .support import assert_error

MASK = "•••"


@pytest.mark.parametrize(
    ("name", "masked"),
    [
        ("Jane Doe", f"J. D{MASK}"),
        ("jane q. doe", f"J. D{MASK}"),
        ("  Jane   Doe  ", f"J. D{MASK}"),
        ("Doe, Jane", f"J. D{MASK}"),
        ("Cher", f"C{MASK}"),
        ("Élodie Ñúñez", f"É. Ñ{MASK}"),
        ("", None),
        ("   ", None),
        (None, None),
        (42, None),
    ],
)
def test_mask_member_name(name, masked):
    assert mask_member_name(name) == masked


def _member_name(api, case_id: str) -> str:
    facts = api.get(f"/cases/{case_id}").json()["facts"]
    return next(f["value"] for f in facts if f["name"] == "member_name")


def test_list_masks_the_member_and_never_sends_the_name(api):
    fresh, done = api.new_case(), api.new_case()
    api.run(done)
    r = api.get("/cases")
    items = {c["case_id"]: c for c in r.json()["items"]}
    full = _member_name(api, done)
    assert items[done]["member"] == mask_member_name(full)
    assert items[done]["member"].endswith(MASK)
    assert items[fresh]["member"] is None  # no intake yet
    for part in full.split():
        if len(part) > 2:
            assert part not in r.text


def test_list_carries_the_risk_score(api):
    case_id = api.new_case()
    api.run(case_id)
    item = api.get("/cases").json()["items"][0]
    risk = api.get(f"/cases/{case_id}").json()["readiness"]["risk"]
    if risk is None:
        assert item["risk_score"] is None
    else:
        assert item["risk_score"] == pytest.approx(risk["probability"])
        assert item["risk"] == risk["label"]


def test_list_filters_by_route_and_risk(api):
    fresh, done = api.new_case(), api.new_case()
    api.run(done)
    detail = api.get(f"/cases/{done}").json()["readiness"]
    route = detail["route"]
    r = api.get("/cases", params={"route": route}).json()
    assert [c["case_id"] for c in r["items"]] == [done] and r["total"] == 1
    other = next(x for x in ("standard", "expedited", "request_documents") if x != route)
    assert api.get("/cases", params={"route": other}).json() == {
        "items": [],
        "total": 0,
        "page": 1,
        "page_size": 20,
    }
    if detail["risk"]:
        r = api.get("/cases", params={"risk": detail["risk"]["label"]}).json()
        assert [c["case_id"] for c in r["items"]] == [done]
    # Filters combine with status: the fresh case has no route.
    r = api.get("/cases", params={"route": route, "status": "new"}).json()
    assert r["items"] == [] and fresh not in {c["case_id"] for c in r["items"]}


def test_list_sorts_by_case_both_ways(api):
    ids = sorted(api.new_case() for _ in range(3))
    asc = api.get("/cases", params={"sort": "case", "order": "asc"}).json()["items"]
    desc = api.get("/cases", params={"sort": "case", "order": "desc"}).json()["items"]
    assert [c["case_id"] for c in asc] == ids
    assert [c["case_id"] for c in desc] == ids[::-1]


def test_list_sorts_by_status(api):
    api.new_case()
    done = api.new_case()
    api.run(done)
    asc = [
        c["status"]
        for c in api.get("/cases", params={"sort": "status", "order": "asc"}).json()["items"]
    ]
    assert asc == sorted(asc) and set(asc) == {"new", "awaiting_approval"}


@pytest.mark.parametrize("key", ["route", "risk"])
@pytest.mark.parametrize("order", ["asc", "desc"])
def test_cases_without_route_or_risk_sort_last(api, key, order):
    fresh, done = api.new_case(), api.new_case()
    api.run(done)
    items = api.get("/cases", params={"sort": key, "order": order}).json()["items"]
    assert [c["case_id"] for c in items] == [done, fresh]


def test_checkpoint_sort_pages(api):
    ids = [api.new_case() for _ in range(3)]
    r = api.get("/cases", params={"sort": "risk", "page": 2}).json()
    assert r["total"] == 3 and r["items"] == []
    r = api.get("/cases", params={"sort": "risk"}).json()
    assert sorted(c["case_id"] for c in r["items"]) == sorted(ids)


def test_list_rejects_unknown_sort_route_risk_and_order(api):
    for params in ({"sort": "member"}, {"route": "x"}, {"risk": "extreme"}, {"order": "up"}):
        assert_error(api.get("/cases", params=params), 422, "invalid_request")


def test_kpis_count_every_case(api):
    empty = api.get("/cases/kpis")
    assert empty.status_code == 200
    assert empty.json() == {
        "awaiting_review": 0,
        "missing_documents": 0,
        "high_risk": 0,
        "approved": 0,
        "total": 0,
    }
    api.new_case()
    done = api.new_case()
    api.run(done)
    readiness = api.get(f"/cases/{done}").json()["readiness"]
    k = api.get("/cases/kpis").json()
    assert k["total"] == 2 and k["awaiting_review"] == 1 and k["approved"] == 0
    assert k["missing_documents"] == int(readiness["route"] == "request_documents")
    high = readiness["risk"] is not None and readiness["risk"]["label"] == "high"
    assert k["high_risk"] == int(high)


def test_kpis_count_approved(api):
    case_id = api.new_case()
    api.run(case_id)
    assert api.decide(case_id, "approved").status_code == 200
    k = api.get("/cases/kpis").json()
    assert k["approved"] == 1 and k["awaiting_review"] == 0


def test_kpis_need_the_api_key(api):
    assert_error(api.get("/cases/kpis", key=None), 401, "missing_api_key")
