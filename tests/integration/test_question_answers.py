"""Answer content of competency questions 7–13 on the demo data (read-only). Each assertion is a fact of the fixtures,
checked against the store where a count is involved, so a wrong answer cannot pass by having the right shape."""
from aci.api import questions
from tests.conftest import A, B, T

NOW = T("10:40")


def ask(demo, n, tenant=A, **params):
    return questions.answer(demo.db, tenant, n, now=NOW, **params)


def test_cq7_separates_a_deployment_from_telemetry_and_a_late_correction(demo):
    out = ask(demo, 7)
    a = out["answer"]
    deployed = [c for c in a["deployment"] if c["label"] == "confirmation-worker"]
    assert deployed and deployed[0]["fields"]["generation"] == {"from": 6, "to": 7} and "image_digest" in deployed[0]["fields"]
    late = {(c["change"], c["label"]) for c in a["late-correction"]}
    assert late == {("added", "Booking API —ownedBy→ team-booking-core"), ("removed", "Booking API —ownedBy→ team-dispatch-platform")}
    assert all("replicas" in " ".join(c["fields"] or {}) or c["fields"] for c in a["telemetry"]) and len(a["telemetry"]) == a["summary"]["telemetry"]
    assert not any(c["label"] == "confirmation-worker" and "image_digest" in (c["fields"] or {}) for c in a["telemetry"])
    assert out["time_scope"]["from"]["snapshot_id"] != out["time_scope"]["to"]["snapshot_id"]
    # the same interval seen with today's knowledge on both sides has no late correction: the owner was always booking-core
    same_knowledge = ask(demo, 7, from_valid=T("10:15"), from_known=NOW, to_valid=NOW, to_known=NOW)["answer"]
    assert same_knowledge["late-correction"] == []


def test_cq8_names_the_stale_series_and_nothing_fresh(demo):
    a = ask(demo, 8)["answer"]
    assert a["decision_scope"] == "Booking API" and a["stale_after_seconds"] == 300
    assert [(x["resource"], x["problem"]) for x in a["lacking"]] == [("rate-cache-0001", "stale series cache.hit_ratio")]
    assert a["lacking"][0]["age_seconds"] == 4860.0 and a["lacking"][0]["last_point_at"].startswith("2026-01-01T09:19:00")
    assert ask(demo, 8, stale_after_seconds=5000)["answer"]["lacking"] == []          # within a wider limit nothing is stale


def test_cq9_lists_only_edges_resting_entirely_on_the_expiring_source(demo):
    out = ask(demo, 9)
    edges = out["answer"]["would_disappear"]
    assert [e["edge"] for e in edges] == ["Booking API —candidateDependsOn→ Analytics"] and edges[0]["all_premises_from_source"] is True
    assert set(edges[0]["premises"]) | {edges[0]["assertion_id"]} == set(out["evidence"])
    assert ask(demo, 9, source="fixture.does-not-exist")["answer"]["would_disappear"] == []


def test_cq10_compares_products_without_calling_them_identical(demo):
    out = ask(demo, 10)
    pairs = {(r["product"], r["comparable_to"]): r for r in out["answer"]}
    lam = pairs[("AWS Lambda", "Azure Functions")]
    assert lam["assumptions"] != lam["other_assumptions"] and lam["assumptions"] and lam["other_assumptions"]
    assert not any(r["product"] == r["comparable_to"] for r in out["answer"])
    assert out["snapshot_id"] is None and "provisional" in out["uncertainty"]       # vocabulary, not a graph state


def test_cq11_allocates_each_line_once_and_keeps_the_rest_visible(demo):
    a = ask(demo, 11)["answer"]
    once, shared = a["allocated_once"], a["shared_not_allocated"]
    assert [(x["resource"], x["billed_cost"], x["currency"]) for x in once] == [("rate-cache-0001", "0.3100", "USD")]
    assert once[0]["declared_consumers"] == ["Booking API"]
    reasons = {x["resource"]: x["why_not"] for x in shared}
    assert reasons["confirmations"] == "resource has several declared consumers"
    assert reasons["orders-replica-b"] == "resource is not a declared dependency of this service"
    charges = [x["charge"] for x in once + shared]
    assert len(charges) == len(set(charges))                                        # no line appears twice
    assert all(isinstance(x["billed_cost"], str) and x["currency"] for x in once + shared)   # exact decimals, currency kept


def test_cq12_configuration_alone_is_not_a_tested_recovery(demo):
    a = ask(demo, 12)["answer"]
    status = {t["target"]: t["status"] for t in a["targets"]}
    assert a["restore_tested"] == ["orders-db"] and status["orders-db"] == "restore-tested"
    assert status["rate-cache-0001"] == "backup configured, never restore-tested"
    assert status["orders-replica-a"] == "restore test failed"
    # the successful test was at 03:00 on the same day: a limit shorter than that age leaves nothing "recent"
    assert ask(demo, 12, max_age_days=0.1)["answer"]["restore_tested"] == []


def test_cq13_separates_evidence_from_claims_awaiting_review(demo):
    a = ask(demo, 13)["answer"]
    by_scope = {x["scope"]: x for x in a["assessments"]}
    assert by_scope["orders-db"]["result"] == "pass" and by_scope["orders-db"]["has_evidence"] is True
    assert [e["reference"] for e in by_scope["orders-db"]["evidence"]] == ["restore-test-orders-3"]
    assert by_scope["booking-api"]["result"] == "unknown" and by_scope["booking-api"]["evidence"] == []
    waiting = {(r["requirement"], r["evidence_attached"]) for r in a["requirements_awaiting_review"]}
    assert waiting == {("Recovery capability is tested", True), ("Capacity is planned", False)}
    assert all(x["review_status"] == "awaiting-review" for x in a["assessments"])   # nothing is reported as accepted


def test_the_other_tenant_gets_its_own_answers(demo):
    for n in (8, 9, 11, 12, 13):
        mine, theirs = ask(demo, n), ask(demo, n, tenant=B)
        assert not set(mine["evidence"]) & set(theirs["evidence"]), n
        assert mine["snapshot_id"] != theirs["snapshot_id"], n
