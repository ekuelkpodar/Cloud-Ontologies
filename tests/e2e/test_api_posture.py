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


RECORDS = "/v1/posture/evaluations/records"


def test_a_recorded_evaluation_keeps_every_answer_and_says_what_changed(api):
    live = evaluate(api, limit=1000).json()
    first = api.post(RECORDS, json={}, headers=OPERATOR)
    assert first.status_code == 201, first.text
    one = first.json()
    assert one["repeated"] is False and one["recorded_by"] == "operator@demo-freight" and one["totals"] == live["summary"]["totals"]
    assert one["answers_recorded"] == live["total"] and one["since_previous"] == {"previous": None, "comparable": False, "reason": "this is the first recorded evaluation"}
    assert "answers" not in one and one["pack"] == {"id": "baseline", "version": "2"} and len(one["rule_ids"]) == 8
    kept = api.get(f"{RECORDS}/{one['evaluation_id']}", headers=OPERATOR).json()
    assert {(a["rule_id"], a["resource_id"], a["status"]) for a in kept["answers"]} == {(r["rule_id"], r["resource_id"], r["status"]) for r in live["results"]}
    # the same facts at a later moment: a new record, comparable, and nothing changed
    second = api.post(RECORDS, json={"known_at": "2026-01-01T12:00:00Z", "valid_at": "2026-01-01T12:00:00Z"}, headers=OPERATOR).json()
    again = api.post(RECORDS, json={"known_at": "2026-01-01T12:00:00Z", "valid_at": "2026-01-01T12:00:00Z"}, headers=OPERATOR).json()
    assert again["repeated"] is True and again["evaluation_id"] == second["evaluation_id"]
    # other parameters: answers may differ for a reason that is not a change in the estate, and the record says so
    other = api.post(RECORDS, json={"parameters": {"supported_kubernetes_minors": ["1.33"]}}, headers=OPERATOR).json()
    assert other["since_previous"]["comparable"] is False and "parameters differ" in other["since_previous"]["reason"] and "counts" not in other["since_previous"]
    listed = api.get(RECORDS, headers=OPERATOR).json()
    assert listed["total"] == 3 and all("answers" not in r for r in listed["items"])
    assert api.post(RECORDS, json={"rule_ids": ["made.up"]}, headers=OPERATOR).status_code == 422
    assert api.post(RECORDS, json={}, headers=ANALYST).status_code == 403 and api.get(RECORDS, headers=ANALYST).status_code == 403
    assert api.get(RECORDS, headers=RIVAL).json()["total"] == 0 and api.get(f"{RECORDS}/{one['evaluation_id']}", headers=RIVAL).status_code == 404
    assert api.post(RECORDS, json={}).status_code == 401


def test_changes_between_records_never_turn_a_missing_answer_into_a_pass(api):
    from aci.security import posture

    db = api.app.state.aci.db

    def made(answers, known_at):
        results = [{"rule_id": r, "resource_id": x, "status": s, "exception": None} for r, x, s in answers]
        totals = {s: sum(a[2] == s for a in answers) for s in ("pass", "fail", "unknown", "stale")}
        return {"pack": posture.PACK, "valid_at": known_at, "known_at": known_at, "parameters": {}, "results": results, "summary": {"totals": totals, "excepted": 0}}

    rules = ["rule.a", "rule.b"]
    before = [("rule.a", "r1", "fail"), ("rule.a", "r2", "fail"), ("rule.a", "r3", "pass"), ("rule.b", "r1", "fail"), ("rule.b", "r4", "pass"), ("rule.b", "r5", "unknown")]
    after = [("rule.a", "r1", "pass"), ("rule.a", "r3", "fail"), ("rule.b", "r1", "fail"), ("rule.b", "r4", "unknown"), ("rule.b", "r5", "fail"), ("rule.b", "r6", "fail")]
    posture.record_evaluation(db, "t-changes", actor="a@t", now="2026-01-01T00:00:00Z", evaluation=made(before, "2026-01-01T00:00:00Z"), rule_ids=rules)
    out = posture.record_evaluation(db, "t-changes", actor="a@t", now="2026-01-02T00:00:00Z", evaluation=made(after, "2026-01-02T00:00:00Z"), rule_ids=rules)
    since = out["since_previous"]
    assert since["comparable"] and since["unchanged"] is False
    assert since["counts"] == {"new_failures": 3, "resolved": 1, "no_longer_evaluated": 1, "no_longer_decided": 1}
    assert [(c["rule_id"], c["resource_id"]) for c in since["resolved"]] == [("rule.a", "r1")]
    assert since["no_longer_evaluated"] == [{"rule_id": "rule.a", "resource_id": "r2", "was": "fail", "now": "not evaluated"}]      # gone is not fixed
    assert {(c["resource_id"], c["was"]) for c in since["new_failures"]} == {("r3", "pass"), ("r5", "unknown"), ("r6", "not evaluated")}
    assert "not a pass" in since["meaning"]["no_longer_evaluated"]
    same = posture.record_evaluation(db, "t-changes", actor="a@t", now="2026-01-03T00:00:00Z", evaluation=made(after, "2026-01-03T00:00:00Z"), rule_ids=rules)
    assert same["since_previous"]["unchanged"] is True and same["since_previous"]["counts"] == dict.fromkeys(since["counts"], 0)
    assert [r["evaluation_id"] for r in posture.recorded_evaluations(db, "t-changes")][0] == same["evaluation_id"]
    assert posture.recorded_evaluations(db, "demo-rival") == []
