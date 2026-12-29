"""Enterprise integration contracts (W12): plan-bound decisions, the outbound call policy and the findings import.
Fixtures only. No counterpart service exists in these tests, and passing them shows nothing about a real one."""
import pytest

from aci.integrations import decisions, outbound
from aci.security import imports
from aci.store.db import open_database
from tests.conftest import Ids, T, auth

KEY = {"aegis-lab": b"fixture-key-not-a-secret"}
BOUND = {"tenant": "t", "plan_digest": "d" * 64, "expected_version": 7, "step": "apply", "scope": "set_replicas"}


def decision(**change):
    d = {"contract": decisions.CONTRACT, "issuer": "aegis-lab", "decision_id": "dec-1", "decision": "ALLOW", "issued_at": T("10:00"), "expires_at": T("10:30")} | BOUND | change
    return d | {"integrity": decisions.tag(d, KEY["aegis-lab"])}


def verify(db, d, **change):
    return decisions.verify(db, d, now=T("10:10"), keys=KEY, **(BOUND | change))


def test_only_a_decision_bound_to_this_plan_step_is_accepted_and_only_once():
    db = open_database(":memory:")
    ok = verify(db, decision())
    assert ok["bound"] and ok["status"] == "pending_local_policy_and_approval" and ok["dispatch"] is False       # a bound ALLOW still dispatches nothing
    assert verify(db, decision())["refusals"] == ["this decision was presented before (replay)"]
    assert verify(db, decision(decision_id="dec-2", decision="DENY"))["status"] == "denied"
    cases = {"another tenant": decision(decision_id="a", tenant="rival"), "different plan digest": decision(decision_id="b", plan_digest="e" * 64),
             "different state version": decision(decision_id="c", expected_version=8), "different step": decision(decision_id="d", step="compensate"),
             "scope": decision(decision_id="e", scope="delete_resource"), "not valid at this time": decision(decision_id="f", expires_at=T("10:05")),
             "no key": decision(decision_id="g", issuer="someone-else"), "unknown decision": decision(decision_id="h", decision="MAYBE")}
    for expected, d in cases.items():
        out = verify(db, d)
        assert not out["bound"] and out["status"] == "refused" and any(expected in r for r in out["refusals"]), (expected, out)
    tampered = decision(decision_id="i") | {"decision": "ALLOW", "expected_version": 7, "plan_digest": "f" * 64}
    assert "the integrity tag does not verify" in verify(db, tampered, plan_digest="f" * 64)["refusals"]
    generic = {"decision": "ALLOW"}                                                         # what the sibling answers today
    assert verify(db, generic)["refusals"][0].startswith("schema mismatch") and verify(db, None)["refusals"] == ["malformed decision (fail closed)"]
    assert "contract" in verify(db, decision(decision_id="j", contract="plan-bound-decision/2"))["refusals"][0]
    refused_then_fixed = decision(decision_id="k", step="verify")
    assert not verify(db, refused_then_fixed)["bound"] and verify(db, refused_then_fixed, step="verify")["bound"]      # a refusal does not burn the id
    assert verify(db, decision(decision_id="dec-1"), tenant="t2", )["refusals"] == ["the decision names another tenant"]


def test_calls_are_bounded_carry_one_idempotency_key_and_degrade():
    sent = []

    def flaky(request):
        sent.append(request)
        if len(sent) < 3:
            raise TimeoutError
        return {"status": "ok", "contract_version": "0.1", "body": {"accepted": True}}
    peer = outbound.Counterpart("defense", flaky, accepted_versions=("0.1",))
    out = peer.call("validate", {"records": 2}, tenant="t", now=0.0, correlation_id="c-1")
    assert out["ok"] and out["attempts"] == 3 and len({r["idempotency_key"] for r in sent}) == 1 and all(r["correlation_id"] == "c-1" for r in sent)
    assert peer.call("validate", {"records": 2}, tenant="other", now=0.0, correlation_id="c-2")["idempotency_key"] != out["idempotency_key"]

    def answer(response):
        return outbound.Counterpart("x", lambda request: response, accepted_versions=("0.1",)).call("op", {}, tenant="t", now=0.0, correlation_id="c")
    assert "contract version '0.2'" in answer({"status": "ok", "contract_version": "0.2", "body": {}})["reason"]
    assert answer({"status": "ok", "contract_version": "0.1", "body": "fine"})["reason"].startswith("schema mismatch")
    assert answer("nonsense")["reason"] == "malformed response" and answer({"status": "denied"}) == answer({"status": "denied"}) | {"attempts": 1, "degraded": True}

    calls = []

    def down(request):
        calls.append(1)
        raise ConnectionError("no route")
    dead = outbound.Counterpart("nde", down, accepted_versions=("1",), max_attempts=2, breaker=outbound.CircuitBreaker(threshold=2, cooldown_s=60))
    assert [dead.call("simulate", {}, tenant="t", now=float(i), correlation_id="c")["reason"] for i in range(2)] == ["unavailable", "unavailable"] and len(calls) == 4
    opened = dead.call("simulate", {}, tenant="t", now=10.0, correlation_id="c")
    assert opened["attempts"] == 0 and opened["degraded"] and "circuit open" in opened["reason"] and len(calls) == 4       # not called while open
    assert dead.call("simulate", {}, tenant="t", now=100.0, correlation_id="c")["attempts"] == 2                           # one probe after the cooldown


def envelope(api_ref, records):
    return {"contract": imports.CONTRACT, "source_system": "acd-fixture", "tenant_ref": api_ref, "generated_at": T("10:00"), "records": records}


def record(**change):
    return {"finding_ref": "F-1", "resource_ref": Ids().orders, "category": "exposure", "severity": "high", "status": "open", "title": "Port 5432 reachable from a wide range",
            "observed_at": T("09:50")} | change


def test_imported_findings_keep_their_origin_are_deduplicated_and_stay_in_their_tenant(api):
    operator, rival, analyst = auth("demo-freight-operator"), auth("demo-rival-operator"), auth("demo-freight-analyst")
    ref = api.get("/v1/findings/external", headers=operator).json()["tenant_ref"]
    assert ref.startswith("tref_") and "demo-freight" not in ref and ref != api.get("/v1/findings/external", headers=rival).json()["tenant_ref"]
    body = envelope(ref, [record(), record(finding_ref="F-2", resource_ref="r_not_ours"), record(finding_ref="F-3", title="password=hunter2 found"),
                          record(finding_ref="F-4", payload={"raw": "log line"}), record(finding_ref="F-5", severity="apocalyptic")])
    first = api.post("/v1/findings/external", json=body, headers=operator).json()
    assert (first["new"], first["updated"]) == (1, 0) and [r["index"] for r in first["rejected"]] == [1, 2, 3, 4] and "not been agreed with a counterpart" in first["note"]
    again = api.post("/v1/findings/external", json=envelope(ref, [record(status="resolved")]), headers=operator).json()
    assert (again["new"], again["updated"]) == (0, 1)
    listed = api.get("/v1/findings/external", headers=operator).json()
    assert listed["total"] == 1 and listed["items"][0]["imports"] == 2 and listed["items"][0]["status"] == "resolved" and listed["items"][0]["origin"].startswith("imported")
    assert api.get("/v1/findings/external?status=open", headers=operator).json()["total"] == 0
    assert api.get("/v1/findings/external", headers=rival).json()["total"] == 0
    rival_ref = api.get("/v1/findings/external", headers=rival).json()["tenant_ref"]
    assert api.post("/v1/findings/external", json=envelope(ref, [record()]), headers=rival).status_code == 422          # an envelope for another tenant
    crossed = api.post("/v1/findings/external", json=envelope(rival_ref, [record()]), headers=rival).json()
    assert crossed["new"] == 0 and crossed["rejected"][0]["reason"] == "resource_ref is not a resource of this tenant"
    for bad in (body | {"contract": "external-findings/2"}, body | {"extra": 1}, envelope(ref, []), {"records": []}, envelope(ref, [record()]) | {"generated_at": "yesterday"}):
        assert api.post("/v1/findings/external", json=bad, headers=operator).status_code == 422
    assert api.post("/v1/findings/external", json=body, headers=analyst).status_code == 403 and api.get("/v1/findings/external").status_code == 401


def test_the_import_refuses_what_the_contract_does_not_name():
    assert imports._check(record()) is None and imports._check(record(evidence_ref="ev:42")) is None
    for bad in (record(resource_ref="has spaces"), record(title=""), record(title="x" * 161), record(title="Bearer abc.def"), record(observed_at="soon"), {"finding_ref": "F"}, "text",
                record(status="ignored"), record(severity=3)):
        assert imports._check(bad) is not None, bad
    with pytest.raises(imports.Refused):
        imports.ingest(open_database(":memory:"), "t", [], expected_tenant_ref="x", now=T("10:00"))
