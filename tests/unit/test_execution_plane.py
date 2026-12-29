"""The execution plane against a mock client only. No cluster exists in these tests."""
import pytest

from aci.governance import execution as ex
from tests.conftest import T

NS, NAME = "lab-booking", "booking-api"


class MockScale:
    """An in-memory stand-in for the scale subresource, with optimistic concurrency like the real API."""

    def __init__(self, replicas=3):
        self.replicas, self.version, self.patches, self.fail = replicas, 10, 0, None

    def read_scale(self, namespace, name):
        return {"replicas": self.replicas, "resource_version": str(self.version)}

    def patch_scale(self, namespace, name, *, replicas, resource_version, dry_run):
        if resource_version != str(self.version):
            raise ex.Refused("conflict", "resource version conflict")
        if dry_run:
            return {}
        self.patches += 1
        if self.fail == "before":
            raise ConnectionError
        self.replicas, self.version = replicas, self.version + 1
        if self.fail == "after":
            raise TimeoutError
        return {}


def plan(**change):
    return {"operation": "kubernetes.deployment.set_replicas", "tenant": "t", "proposer": "ana", "target": {"environment": "lab-1", "namespace": NS, "name": NAME},
            "parameters": {"replicas": 5}, "steps": ["apply", "verify"], "policy_version": "p1", "evidence_ids": ["e1"], "expires_at": T("11:00"),
            "expected_version": "10"} | change


def admit(p=None, **change):
    p = p or plan()
    digest = ex.plan_digest(p)
    args = {"principal": {"verified": True, "tenant": "t", "scopes": ["kubernetes.deployment.set_replicas"]},
            "approval": {"digest": digest, "operation": p["operation"], "approver": "bo", "expires_at": T("10:50")},
            "settings": {"mode": "approved-lab", "kill_switch": False}, "policy": {"decision": "allow", "plan_digest": digest},
            "state": {"resource_version": "10", "competing_controllers": [], "evidence_age_s": 30},
            "limits": {"targets": [("lab-1", NS, NAME)], "max_dispatches_per_hour": 2, "max_evidence_age_s": 300}, "now": T("10:40"), "dispatched_in_window": 0,
            "preview": {"digest": digest, "ok": True}, "model_basis": {"supports_change_outside_simulation": True, "reasons": []}} | change
    return ex.admit(p, **args)


def test_every_admission_condition_refuses_on_its_own():
    assert admit()["admitted"] and admit()["failed"] == []
    digest = ex.plan_digest(plan())
    cases = {
        "mode dispatches": {"settings": {"mode": "simulated", "kill_switch": False}},
        "kill switch off": {"settings": {"mode": "approved-lab", "kill_switch": True}},
        "principal verified for this tenant and scope": {"principal": {"verified": True, "tenant": "rival", "scopes": ["kubernetes.deployment.set_replicas"]}},
        "target on the allowlist": {"limits": {"targets": [("lab-1", NS, "other")], "max_dispatches_per_hour": 2, "max_evidence_age_s": 300}},
        "rate limit": {"dispatched_in_window": 2},
        "plan not expired": {"now": T("11:00")},
        "independent approval of this digest": {"approval": {"digest": digest, "operation": plan()["operation"], "approver": "ana", "expires_at": T("10:50")}},
        "current policy allows": {"policy": None},
        "state reloaded and version unchanged": {"state": {"resource_version": "11", "competing_controllers": [], "evidence_age_s": 30}},
        "evidence fresh": {"state": {"resource_version": "10", "competing_controllers": [], "evidence_age_s": 301}},
        "preview ran for this digest": {"preview": {"digest": "x", "ok": True}},
    }
    for name, change in cases.items():
        out = admit(**change)
        assert not out["admitted"] and name in out["failed"], (name, out["failed"])
    # a prediction from an uncalibrated or generated-data model supports nothing outside simulation
    for basis in (None, {}, {"supports_change_outside_simulation": False, "reasons": ["the model is uncalibrated, not validated"]}, {"supports_change_outside_simulation": "yes"}):
        assert admit(model_basis=basis)["failed"] == ["prediction rests on a validated, measured model"], basis
    assert "independent approval of this digest" in admit(approval={"digest": "0" * 64, "operation": plan()["operation"], "approver": "bo", "expires_at": T("10:50")})["failed"]
    assert "independent approval of this digest" in admit(approval={"digest": digest, "operation": plan()["operation"], "approver": "bo", "expires_at": T("10:30")})["failed"]
    assert "current policy allows" in admit(policy={"decision": "allow", "plan_digest": digest, "failed_closed": True})["failed"]
    assert "state reloaded and version unchanged" in admit(state={"resource_version": "10", "competing_controllers": ["hpa"], "evidence_age_s": 30})["failed"]
    assert "kill switch off" in admit(settings={"mode": "approved-lab"})["failed"]                       # unreadable is not off
    for bad in (plan(parameters={"replicas": 500}), plan(parameters={"replicas": 5, "command": "rm -rf"}), plan(parameters={"replicas": True})):
        assert "parameters within registered bounds" in admit(bad)["failed"]
    assert admit(plan(operation="shell.run"))["failed"][0] == "operation is registered"
    incomplete = {k: v for k, v in plan().items() if k != "evidence_ids"}
    assert not ex.admit(incomplete, principal={}, approval=None, settings={}, policy=None, state=None, limits={}, now=T("10:40"), dispatched_in_window=0, preview=None)["admitted"]
    assert not ex.admit(plan(), principal=None, approval=None, settings=None, policy=None, state=None, limits=None, now="x", dispatched_in_window=0, preview=None)["admitted"]
    assert ex.plan_digest(plan()) != ex.plan_digest(plan(parameters={"replicas": 6})) and ex.plan_digest(plan()) != ex.plan_digest(plan(expected_version="11"))


def adapter(client, **kw):
    return ex.LabScaleAdapter(client, "lab-1", frozenset({(NS, NAME)}), **({"enabled": True} | kw))


def test_the_adapter_is_off_by_default_and_a_preview_changes_nothing():
    client = MockScale()
    with pytest.raises(ex.Refused, match="disabled"):
        ex.LabScaleAdapter(client, "lab-1", frozenset({(NS, NAME)})).preview(NS, NAME, replicas=5, digest="d")
    a = adapter(client)
    preview = a.preview(NS, NAME, replicas=5, digest="d")
    assert preview["diff"] == {"replicas": {"from": 3, "to": 5}} and preview["is_permission"] is False and (client.replicas, client.patches) == (3, 0)
    for args in ((NS, "other", 5), ("kube-system", NAME, 5), (NS, NAME, 0), (NS, NAME, 51)):
        with pytest.raises(ex.Refused):
            a.preview(args[0], args[1], replicas=args[2], digest="d")
    for admission in ({}, {"admitted": False, "failed": ["x"]}, {"admitted": True, "failed": ["x"]}, {"admitted": "yes"}):
        with pytest.raises(ex.Refused, match="admission"):
            a.dispatch(NS, NAME, replicas=5, admission=admission, expected_version="10")
    assert client.patches == 0


def test_one_effect_per_plan_reconciliation_after_a_lost_answer_and_safe_compensation():
    client, ok = MockScale(), admit()
    a = adapter(client)
    assert a.dispatch(NS, NAME, replicas=5, admission=ok, expected_version="10") == {"previous": 3, "requested": 5} and a.verify(NS, NAME, replicas=5)["ok"]
    with pytest.raises(ex.Refused, match="changed since"):                     # replaying the same plan has no second effect
        a.dispatch(NS, NAME, replicas=5, admission=ok, expected_version="10")
    assert client.patches == 1 and a.compensate(NS, NAME, set_by_us=5, previous=3, version_after_ours="11") == {"compensated": True, "restored": 3}

    lost = MockScale()
    lost.fail = "after"                                                        # applied, but the answer never arrived
    b = adapter(lost)
    with pytest.raises(ex.Uncertain):
        b.dispatch(NS, NAME, replicas=5, admission=ok, expected_version="10")
    assert b.reconcile(NS, NAME, replicas=5, expected_version="10")["applied"] is True and lost.patches == 1 and b.log[-1]["status"] == "uncertain"

    never = MockScale()
    never.fail = "before"                                                      # nothing applied
    c = adapter(never)
    with pytest.raises(ex.Uncertain):
        c.dispatch(NS, NAME, replicas=5, admission=ok, expected_version="10")
    assert c.reconcile(NS, NAME, replicas=5, expected_version="10")["applied"] is False

    raced = MockScale()
    d = adapter(raced)
    d.dispatch(NS, NAME, replicas=5, admission=ok, expected_version="10")
    raced.replicas, raced.version = 8, 12                                      # someone else scaled it afterwards
    out = d.compensate(NS, NAME, set_by_us=5, previous=3, version_after_ours="11")
    assert out["compensated"] is False and raced.replicas == 8 and d.reconcile(NS, NAME, replicas=5, expected_version="10")["applied"] is None
    assert all("body" not in entry and "response" not in entry for entry in d.log)
    assert all(not any(word in name for word in ("delete", "exec", "secret", "role")) for name in ex.OPERATIONS)
