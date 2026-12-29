"""Posture rules over HTTP: answers on recorded facts, unknown when the fact is missing, exceptions that expire."""
from tests.conftest import Ids, auth

OPERATOR, ANALYST, RIVAL = auth("demo-freight-operator"), auth("demo-freight-analyst"), auth("demo-rival-operator")
URL = "/v1/posture/evaluations"


def evaluate(api, headers=OPERATOR, **body):
    return api.post(URL, json=body, headers=headers)


def test_missing_facts_are_unknown_and_the_summary_claims_no_compliance(api):
    out = evaluate(api).json()
    totals = out["summary"]["totals"]
    assert out["tenant"] == "demo-freight" and totals["unknown"] > totals["pass"] > 0 and totals["fail"] > 0 and out["total"] == sum(totals.values())
    assert 0 < out["summary"]["decided_share"] < 1 and "Not a compliance statement" in out["summary"]["note"]
    assert any("Nothing was scanned" in line for line in out["limitations"]) and out["pack"]["control_mappings"].startswith("none")
    assert [r["status"] for r in out["results"]] == sorted((r["status"] for r in out["results"]), key=["fail", "stale", "unknown", "pass"].index)
    buckets = out["summary"]["by_rule"]["storage.public-access"]
    assert buckets["pass"] == 1 and buckets["unknown"] == 3 and buckets["fail"] == 0          # one bucket states its access; three say nothing
    fails = [r for r in out["results"] if r["status"] == "fail"]
    assert all(r["priority"] > 0 and r["remediation_suggestion"] and r["evidence"] is not None for r in fails)
    assert all(r["priority"] is None and r["remediation_suggestion"] is None for r in out["results"] if r["status"] != "fail")
    orders = next(r for r in fails if r["rule_id"] == "database.multi-zone")
    assert orders["resource_id"] == Ids().orders and orders["relied_on_by"] >= 1 and orders["priority"] > 2.0      # relied on, so ranked above its bare severity
    assert out["coverage_gaps"] and out["coverage_gaps"][0]["status"] == "access_denied" and "nothing is concluded" in out["coverage_gaps"][0]["meaning"]
    only = evaluate(api, statuses=["fail"], limit=2).json()
    assert only["total"] == totals["fail"] and len(only["results"]) == 2
    rules = api.get("/v1/posture/rules", headers=OPERATOR).json()
    assert {r["id"] for r in rules["rules"]} == set(out["summary"]["by_rule"]) and "supported_kubernetes_minors" in rules["parameters"]


def test_a_rule_that_needs_a_parameter_concludes_nothing_without_it_and_old_facts_are_stale(api):
    rule = {"rule_ids": ["kubernetes.version-supported"]}
    bare = evaluate(api, **rule).json()
    assert bare["summary"]["totals"] == {"pass": 0, "fail": 0, "unknown": bare["total"], "stale": 0} and "nothing is concluded" in bare["results"][0]["reason"]
    recorded = {".".join(str(c["reason"]).split("'")[1].lstrip("v").split(".")[:2])
                for c in evaluate(api, **rule, parameters={"supported_kubernetes_minors": ["0.0"]}).json()["results"] if c["status"] == "fail"}
    assert recorded
    told = evaluate(api, **rule, parameters={"supported_kubernetes_minors": sorted(recorded)[:1]}).json()
    assert told["summary"]["totals"]["pass"] >= 1 and told["parameters"] == {"supported_kubernetes_minors": sorted(recorded)[:1]}
    assert told["summary"]["totals"]["pass"] + told["summary"]["totals"]["fail"] == len([1 for c in told["results"] if "recorded version" in c["reason"]])
    old = evaluate(api, parameters={"stale_after_s": 60}).json()["summary"]["totals"]
    assert old["stale"] > 0 and old["pass"] + old["fail"] < 16                        # the same facts, now too old to rely on
    for bad in ({"rule_ids": ["made.up"]}, {"parameters": {"assume_compliant": True}}, {"parameters": {"stale_after_s": -1}}, {"parameters": {"stale_after_s": "soon"}},
                {"statuses": ["compliant"]}, {"tenant": "demo-rival"}):
        assert evaluate(api, **bad).status_code == 422, bad


def test_an_exception_marks_a_failure_as_accepted_and_never_as_a_pass(api):
    ids = Ids()
    body = {"rule_id": "database.multi-zone", "resource_id": ids.orders, "owner": "team-booking-core", "justification": "replicas in two zones cover it",
            "expires_at": "2026-03-01T00:00:00Z"}
    before = evaluate(api).json()["summary"]["totals"]
    made = api.post("/v1/posture/exceptions", json=body, headers=OPERATOR)
    assert made.status_code == 201 and made.json()["active"] and made.json()["created_by"] == "operator@demo-freight"
    after = evaluate(api).json()
    row = next(r for r in after["results"] if r["rule_id"] == "database.multi-zone" and r["resource_id"] == ids.orders)
    assert row["status"] == "fail" and row["exception"]["owner"] == "team-booking-core" and after["summary"]["totals"] == before and after["summary"]["excepted"] == 1
    assert [r["exception"] is not None for r in after["results"] if r["status"] == "fail"][-1] is True       # accepted failures sort after open ones
    assert api.get("/v1/posture/exceptions", headers=OPERATOR).json()["total"] == 1
    later = evaluate(api, valid_at="2026-01-01T10:40:00Z").json()
    assert later["summary"]["excepted"] == 1
    for change, status in (({"expires_at": "2027-06-01T00:00:00Z"}, 422), ({"expires_at": "2025-01-01T00:00:00Z"}, 422), ({"rule_id": "made.up"}, 422),
                           ({"justification": " "}, 422), ({"resource_id": "r_nothere"}, 404)):
        assert api.post("/v1/posture/exceptions", json=body | change, headers=OPERATOR).status_code == status, change
    assert api.post("/v1/posture/exceptions", json=body, headers=RIVAL).status_code == 404        # not the rival's resource
    assert api.get("/v1/posture/exceptions", headers=RIVAL).json()["total"] == 0
    rival = evaluate(api, RIVAL).json()
    assert rival["tenant"] == "demo-rival" and rival["summary"]["excepted"] == 0 and ids.orders not in {r["resource_id"] for r in rival["results"]}
    assert evaluate(api, ANALYST).status_code == 403 and api.post("/v1/posture/exceptions", json=body, headers=ANALYST).status_code == 403
    assert api.post(URL, json={}).status_code == 401
