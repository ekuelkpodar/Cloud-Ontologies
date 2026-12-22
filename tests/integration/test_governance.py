"""M6 — governed operation (brief §10). Every blocking test asserts the executor was never called."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from aci.api import questions, service
from aci.api.auth import DEMO_PRINCIPALS
from aci.governance import policy as pol
from aci.governance import service as gov
from aci.ingestion.loader import FixtureLoader
from aci.store.db import open_database
from aci.twin import experiments, scenario
from tests.conftest import A, Ids

OPERATOR, APPROVER, ANALYST, AGENT = (DEMO_PRINCIPALS[f"demo-freight-{r}"] for r in ("operator", "approver", "analyst", "agent"))
RIVAL = DEMO_PRINCIPALS["demo-rival-operator"]


class World:
    def __init__(self, engine=None, simulated=True, db=None):
        self.loader = FixtureLoader(db or open_database())
        self.loader.run()
        self.db, self.clock = self.loader.db, self.loader.clock
        self.gov = gov.Governance(self.db, self.clock, engine=engine)
        self.runner = experiments.Runner(self.db, self.clock, synchronous=True)
        self.sc, self.exp = self.fresh_evidence()
        if simulated:
            gov.set_settings(self.db, OPERATOR, self.clock.now(), mode="simulated")
        self.before = self.observed()

    def fresh_evidence(self, overrides=None, at=None, pods=5):
        now = at or self.clock.now()
        snap = service.create_snapshot(self.db, A, name=None, as_of=now, known_at=now, now=self.clock.now())
        sc = scenario.create(self.db, A, OPERATOR.actor, name=f"burst@{now}", now=self.clock.now(), snapshot_id=snap["snapshot_id"],
                             overrides=overrides or {})
        # a short run at the proposed end state is enough evidence for the lifecycle tests; M5 covers plan comparison
        exp = self.runner.submit(A, OPERATOR.actor, scenario_id=sc["scenario_id"], kind="run",
                                 request={"controller": "fixed", "seed": 1, "overrides": {
                                     "api.ready_pods": pods, "workload.duration_s": 120, "workload.warmup_s": 20,
                                     "workload.segments": [{"start_s": 0, "rate_rps": 50}]}})
        assert exp["status"] == "succeeded", exp
        return sc, exp

    def observed(self):
        return {t: self.db.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("events", "assertions", "projection_edges")}

    def propose(self, who=OPERATOR, to=5, **kw):
        body = {"scenario_id": self.sc["scenario_id"], "experiment_id": self.exp["experiment_id"], "to": to} | kw
        return self.gov.propose(who, gov.ProposalRequest(**body))

    def authorized(self, **kw):
        p = self.propose(**kw)
        assert p["state"] == "pending_approval", p
        p = self.gov.review(APPROVER, p["proposal_id"], decision="approve", digest=p["digest"])
        assert p["state"] == "authorized", p
        return p

    def target(self):
        return gov.target_state(self.db, A, Ids().booking_deploy)

    def codes(self, proposal):
        return {r["code"] for r in self.gov.decision(OPERATOR, proposal["proposal_id"])["why_denied"]}


@pytest.fixture()
def w():
    return World()


def blocked(w, proposal, code):
    """The proposal was denied for `code`, the executor was never called and the synthetic target is untouched."""
    assert proposal["state"] == "denied", proposal
    assert code in w.codes(proposal), w.codes(proposal)
    assert w.gov.executor.calls == 0
    assert w.target()["replicas"] == 4 and w.target()["last_change_id"] is None
    assert w.observed() == w.before


# ------------------------------------------------------------------------------- happy path
def test_successful_simulated_action_with_audit(w):
    p = w.propose()
    plan = p["plan"]
    assert (plan["from"], plan["to"], plan["expected_version"], plan["operation"], plan["mode"]) == (4, 5, "17", "set_replicas", "simulated")
    assert plan["bounds"] == {"minimum": 3, "maximum": 8, "maximum_step": 1} and plan["compensation"] == {"operation": "set_replicas", "to": 4}
    assert plan["policy_version"] == "demo-v1" and plan["verification"] == {"window_seconds": 180, "p95_limit_ms": 200}
    assert plan["target_uid"] == Ids().booking_deploy and p["state"] == "pending_approval" and p["automatic_dispatch"] is False
    p = w.gov.review(APPROVER, p["proposal_id"], decision="approve", digest=p["digest"])
    assert p["state"] == "authorized" and w.gov.executor.calls == 0            # authorization alone dispatches nothing
    p = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="exec-1")
    assert p["state"] == "succeeded" and p["verification"]["passed"] and p["verification"]["p95_ms"] <= 200
    assert w.gov.executor.calls == 1
    t = w.target()
    assert (t["replicas"], t["resource_version"], t["last_change_id"]) == (5, 18, f"{p['proposal_id']}:apply")
    d = w.gov.decision(OPERATOR, p["proposal_id"])
    assert [x["to_state"] for x in d["timeline"]] == ["proposed", "simulated", "evaluated", "pending_approval", "authorized", "preflight",
                                                      "executing", "verifying", "succeeded"]
    assert [x["decision"] for x in d["policy_decisions"]] == ["pending_approval", "allow", "allow"]
    assert d["approvals"][0]["approver"] == APPROVER.actor and d["approvals"][0]["digest"] == p["digest"] and d["digest_valid"]
    assert d["executions"][0]["before_state"]["replicas"] == 4 and d["executions"][0]["after_state"]["replicas"] == 5
    assert all(x["actor"] and x["at"] for x in d["timeline"])
    # the observed graph is unchanged: the Deployment still reports four replicas
    assert w.observed() == w.before
    live = service.resource_detail(w.db, A, Ids().booking_deploy, w.clock.now(), w.clock.now())
    assert live["resource"]["attributes"]["spec_replicas"] == 4


def test_forced_regression_is_compensated_and_verified(w):
    p = w.authorized()
    gov.inject(w.db, OPERATOR, Ids().booking_deploy, fault={"kind": "database_slowdown", "factor": 4})
    p = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="exec-1")
    assert p["state"] == "compensated" and p["verification"]["status"] == "regressed" and p["verification"]["p95_ms"] > 200
    t = w.target()
    assert (t["replicas"], t["resource_version"], t["last_change_id"]) == (4, 19, f"{p['proposal_id']}:compensate")
    assert w.gov.executor.calls == 2
    d = w.gov.decision(OPERATOR, p["proposal_id"])
    assert [x["to_state"] for x in d["timeline"]][-4:] == ["executing", "verifying", "compensating", "compensated"]
    assert [x["step"] for x in d["executions"]] == ["apply", "compensate"] and all(x["status"] == "applied" for x in d["executions"])
    assert d["policy_decisions"][-1]["step"] == "compensate" and d["policy_decisions"][-1]["decision"] == "allow"   # rollback is governed too
    assert w.observed() == w.before


# --------------------------------------------------------------------- §10.3 blocking tests
def test_wrong_tenant(w):
    with pytest.raises(service.NotFound):
        w.propose(who=RIVAL)
    p = w.authorized()
    for call in (lambda: w.gov.get(RIVAL, p["proposal_id"]), lambda: w.gov.execute(RIVAL, p["proposal_id"], idempotency_key="x"),
                 lambda: w.gov.decision(RIVAL, p["proposal_id"]), lambda: w.gov.review(RIVAL, p["proposal_id"], decision="approve", digest=p["digest"])):
        with pytest.raises(service.NotFound):
            call()
    assert w.gov.list(RIVAL) == [] and w.gov.executor.calls == 0
    # a stored plan whose tenant field was rewritten is denied by policy
    w.db.execute("UPDATE proposals SET plan = replace(plan, 'demo-freight', 'demo-rival') WHERE proposal_id = ?", (p["proposal_id"],))
    blocked(w, w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k"), "wrong_tenant")


def test_disabled_lab(w):
    with pytest.raises(gov.Refused) as err:
        gov.set_settings(w.db, OPERATOR, w.clock.now(), mode="approved-lab")
    assert err.value.code == "lab_disabled"
    blocked(w, w.propose(mode="approved-lab"), "lab_disabled")
    blocked(w, w.propose(mode="bounded-lab"), "lab_disabled")


def test_unexpected_cluster_uid(w):
    p = w.authorized()
    w.db.execute("UPDATE sim_targets SET cluster_scope = 'cluster/ffffffff-0000-4000-8000-000000000000'")
    blocked(w, w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k"), "unexpected_cluster")


def test_unapproved_target(w):
    worker = scenario.GraphView(w.db, A, w.clock.now()).find(cls="Deployment")
    other = next(n.id for n in worker if n.id != Ids().booking_deploy)
    p = w.propose(target_uid=other)
    assert p["state"] == "denied" and "unapproved_target" in w.codes(p) and w.gov.executor.calls == 0
    assert gov.target_state(w.db, A, other)["last_change_id"] is None and w.observed() == w.before
    with pytest.raises(gov.Refused) as err:
        w.propose(target_uid="r_doesnotexist")
    assert err.value.code == "unapproved_target"
    with pytest.raises(gov.Refused):     # the executor refuses on its own as well
        w.gov.executor.set_replicas(A, other, to=3, expected_version=6, change_id="x", now=w.clock.now())


def test_mismatched_namespace(w):
    p = w.authorized()
    w.db.execute("UPDATE sim_targets SET namespace = 'kube-system'")
    blocked(w, w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k"), "namespace_mismatch")


def test_stale_snapshot(w):
    w.sc, w.exp = w.fresh_evidence(at="2026-01-01T10:20:00Z")     # evidence 20 minutes old
    blocked(w, w.propose(), "stale_snapshot")


def test_stale_projection(w):
    """A graph read model that is behind the store blocks a decision until it has caught up."""
    from aci.graph.projection import Projector
    head = w.db.scalar("SELECT last_outbox_seq FROM projection_checkpoints WHERE projection = 'graph'")
    w.db.execute("UPDATE projection_checkpoints SET last_outbox_seq = ? WHERE projection = 'graph'", (head - 1,))
    blocked(w, w.propose(), "stale_projection")
    assert Projector(w.db, w.clock).run() == 1
    assert w.propose()["state"] == "pending_approval"


def test_unfinished_scan_of_an_evidence_source(w):
    """A source the decision rests on whose last scan did not complete blocks it; an unrelated source does not."""
    w.db.execute("UPDATE source_coverage SET status = 'partial' WHERE tenant_id = 'demo-freight' AND source = 'fixture.azure.arm'")
    assert w.propose()["state"] == "pending_approval"                  # no evidence for this change comes from that source
    one = w.db.one("SELECT native_kind FROM source_coverage WHERE tenant_id = 'demo-freight' AND source = 'fixture.kubernetes' ORDER BY native_kind")
    for status in ("partial", "throttled", "access_denied", "error"):
        w.db.execute("UPDATE source_coverage SET status = ? WHERE tenant_id = 'demo-freight' AND source = 'fixture.kubernetes' AND native_kind = ?",
                     (status, one["native_kind"]))
        blocked(w, w.propose(), "source_incomplete")
    w.db.execute("UPDATE source_coverage SET status = 'complete' WHERE tenant_id = 'demo-freight' AND source = 'fixture.kubernetes'")
    assert w.propose()["state"] == "pending_approval"


def test_policy_outage_fails_closed():
    class Down:
        engine = "opa"

        def evaluate(self, doc):
            raise pol.PolicyUnavailable("connection refused")

    w = World(engine=Down())
    p = w.propose()
    blocked(w, p, "policy_unavailable")
    assert w.gov.decision(OPERATOR, p["proposal_id"])["timeline"][-1]["detail"]["failed_closed"] is True
    # an unreachable local OPA behaves the same through the real client
    w2 = World(engine=pol.OpaPolicy("http://127.0.0.1:9", timeout=0.2))
    blocked(w2, w2.propose(), "policy_unavailable")


def test_policy_outage_between_approval_and_execution(w):
    p = w.authorized()

    class Down:
        engine = "opa"

        def evaluate(self, doc):
            raise TimeoutError("timed out")

    w.gov.engine = Down()
    blocked(w, w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k"), "policy_unavailable")


@pytest.mark.parametrize("bad", [None, {}, {"decision": "allow"}, {"decision": "ALLOW", "reasons": [], "policy_version": "demo-v1"},
                                 {"decision": "allow", "reasons": [], "policy_version": "other"}, {"decision": "deny", "reasons": [], "policy_version": "demo-v1"},
                                 {"decision": "allow", "reasons": "none", "policy_version": "demo-v1"}, "allow", ["allow"]])
def test_invalid_decision_fails_closed(bad):
    class Garbled:
        engine = "opa"

        def evaluate(self, doc):
            return bad

    w = World(engine=Garbled())
    blocked(w, w.propose(), "invalid_decision")


def test_missing_evidence(w):
    failed = w.runner.submit(A, OPERATOR.actor, scenario_id=w.sc["scenario_id"], kind="run", request={"controller": "fixed", "seed": 1})
    assert failed["status"] == "succeeded" and not failed["result"]["summary"]["accept_slo_met"]   # four replicas miss the objective
    w.exp = failed
    blocked(w, w.propose(), "missing_evidence")
    other_sc, _ = w.fresh_evidence(overrides={"cache.hit_rate": 0.7})
    w.sc = other_sc                                   # an experiment for a different scenario is not evidence for this one
    blocked(w, w.propose(), "missing_evidence")


def test_expired_approval(w):
    p = w.authorized()
    w.clock.advance(121)
    with pytest.raises(gov.Refused) as err:
        w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k")
    assert err.value.code == "expired" and w.gov.get(OPERATOR, p["proposal_id"])["state"] == "expired" and w.gov.executor.calls == 0
    q = w.propose()                                   # a fresh proposal on now-stale evidence expires before review, too
    w.clock.advance(121)
    with pytest.raises(gov.Refused) as err:
        w.gov.review(APPROVER, q["proposal_id"], decision="approve", digest=q["digest"])
    assert err.value.code == "expired" and w.target()["replicas"] == 4


def test_altered_proposal(w):
    p = w.propose()
    with pytest.raises(gov.Refused) as err:           # a review bound to another digest is refused
        w.gov.review(APPROVER, p["proposal_id"], decision="approve", digest="sha256:" + "0" * 64)
    assert err.value.code == "digest_mismatch"
    p = w.gov.review(APPROVER, p["proposal_id"], decision="approve", digest=p["digest"])
    plan = json.loads(w.db.scalar("SELECT plan FROM proposals WHERE proposal_id = ?", (p["proposal_id"],)))
    plan["to"] = 6                                    # the plan changes after approval
    w.db.execute("UPDATE proposals SET plan = ? WHERE proposal_id = ?", (service.canonical_json(plan), p["proposal_id"]))
    blocked(w, w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k"), "altered_proposal")


def test_client_cannot_widen_bounds_or_add_fields(w):
    for wide in ({"minimum": 1, "maximum": 8, "maximum_step": 1}, {"minimum": 3, "maximum": 20, "maximum_step": 1}, {"minimum": 3, "maximum": 8, "maximum_step": 4}):
        with pytest.raises(gov.Refused) as err:
            w.propose(bounds=wide)
        assert err.value.code == "bounds_widened"
    for extra in ({"command": "kubectl scale"}, {"expected_version": "1"}, {"tenant_id": "demo-rival"}, {"policy_version": "x"}, {"from": 1}):
        with pytest.raises(ValidationError):
            w.propose(**extra)
    with pytest.raises(ValidationError):
        w.propose(to="5")                             # strict types
    with pytest.raises(gov.Refused):
        w.propose(operation="delete")
    narrow = w.propose(bounds={"minimum": 4, "maximum": 6, "maximum_step": 1})
    assert narrow["plan"]["bounds"]["maximum"] == 6
    assert w.db.scalar("SELECT COUNT(*) FROM proposals") == 1 and w.gov.executor.calls == 0
    blocked(w, w.propose(to=6), "step")
    blocked(w, w.propose(to=4), "no_change")


def test_duplicate_event_and_repeated_execution_request(w):
    a = w.propose(idempotency_key="prop-1")
    b = w.propose(idempotency_key="prop-1")           # the same request delivered twice creates one proposal
    assert b["proposal_id"] == a["proposal_id"] and b["idempotent_replay"] and w.db.scalar("SELECT COUNT(*) FROM proposals") == 1
    with pytest.raises(gov.Refused) as err:
        w.propose(to=3, idempotency_key="prop-1")
    assert err.value.code == "idempotency_conflict"
    p = w.gov.review(APPROVER, a["proposal_id"], decision="approve", digest=a["digest"])
    with pytest.raises(gov.Refused) as err:
        w.gov.review(APPROVER, a["proposal_id"], decision="approve", digest=a["digest"])
    assert err.value.code == "not_pending"
    first = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="exec-1")
    again = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="exec-1")
    other_key = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="exec-2")
    assert first["state"] == "succeeded" and again["idempotent_replay"] and other_key["idempotent_replay"]
    assert w.gov.executor.calls == 1 and w.target()["replicas"] == 5 and w.target()["resource_version"] == 18


def test_concurrent_controller(w):
    p = w.authorized()
    gov.inject(w.db, OPERATOR, Ids().booking_deploy, controllers=["hpa/booking-api"])
    blocked(w, w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k"), "concurrent_controller")


def test_cooldown_violation_and_action_rate(w):
    p = w.authorized()
    assert w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="e1")["state"] == "succeeded"
    w.clock.advance(30)                                # cooldown is 60 s
    q = w.propose(to=6)
    assert q["state"] == "denied" and "cooldown" in w.codes(q) and w.gov.executor.calls == 1 and w.target()["replicas"] == 5
    w.clock.advance(60)
    r = w.propose(to=6)
    assert r["state"] == "pending_approval"
    w.db.execute("UPDATE executions SET at = ?", (w.clock.now(),))
    for i in range(3):
        w.db.insert("executions", {"tenant_id": A, "proposal_id": p["proposal_id"], "step": f"x{i}", "idempotency_key": f"x{i}", "status": "applied",
                                   "at": w.clock.now()})
    r = w.gov.review(APPROVER, r["proposal_id"], decision="approve", digest=r["digest"])
    assert r["state"] == "denied" and "action_rate" in w.codes(r) and w.gov.executor.calls == 1


def test_insufficient_headroom(w):
    w.sc, w.exp = w.fresh_evidence(overrides={"database.reserved_connections": 40}, pods=4)     # (80 − 40 − 8) ÷ 8 = 4 pods at most
    blocked(w, w.propose(), "insufficient_headroom")


def test_new_deployment(w):
    p = w.authorized()
    gov.inject(w.db, OPERATOR, Ids().booking_deploy, redeploy=True)
    out = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k")
    assert out["state"] == "denied" and "new_deployment" in w.codes(out) and w.gov.executor.calls == 0 and w.target()["replicas"] == 4


def test_kill_switch(w):
    p = w.authorized()
    gov.set_settings(w.db, OPERATOR, w.clock.now(), kill_switch=True)
    blocked(w, w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k"), "kill_switch")
    blocked(w, w.propose(), "kill_switch")
    with pytest.raises(gov.Refused):                  # the executor checks the switch itself, not only the API
        w.gov.executor.set_replicas(A, Ids().booking_deploy, to=5, expected_version=17, change_id="x", now=w.clock.now())
    assert w.target()["replicas"] == 4


def test_interrupted_rollback_is_reconciled_not_repeated(w):
    p = w.authorized()
    gov.inject(w.db, OPERATOR, Ids().booking_deploy, fault={"kind": "database_slowdown", "factor": 4})
    real = w.gov.executor.set_replicas
    calls = {"n": 0}

    def flaky(*a, **kw):
        calls["n"] += 1
        if calls["n"] == 2:                           # the rollback is applied but its acknowledgement is lost
            w.gov.executor.fail_acknowledgement = True
        return real(*a, **kw)

    w.gov.executor.set_replicas = flaky
    p = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k")
    assert p["state"] == "compensating" and w.target()["replicas"] == 4
    p = w.gov.resume(OPERATOR, p["proposal_id"])
    assert p["state"] == "compensated" and calls["n"] == 2 and w.target()["resource_version"] == 19     # reconciled: no third call
    with pytest.raises(gov.Refused):
        w.gov.resume(OPERATOR, p["proposal_id"])


def test_lost_acknowledgement_is_reconciled_before_any_retry(w):
    p = w.authorized()
    w.gov.executor.fail_acknowledgement = True
    p = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k")
    assert p["state"] == "unknown" and w.target()["replicas"] == 5
    assert w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k2")["idempotent_replay"] and w.gov.executor.calls == 1
    p = w.gov.resume(OPERATOR, p["proposal_id"])
    assert p["state"] == "succeeded" and w.gov.executor.calls == 1 and w.target()["resource_version"] == 18


def test_restart_during_verification_resumes(w):
    p = w.authorized()
    original = w.gov._verify
    w.gov._verify = lambda *a, **kw: None             # the process stops right after the change is applied
    p = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k")
    assert p["state"] == "verifying"
    w.gov._verify = original
    assert w.gov.resume(OPERATOR, p["proposal_id"])["state"] == "succeeded" and w.gov.executor.calls == 1


def test_rollback_halts_when_a_later_deployment_conflicts(w):
    p = w.authorized()
    gov.inject(w.db, OPERATOR, Ids().booking_deploy, fault={"kind": "database_slowdown", "factor": 4})
    original = w.gov._compensate
    w.gov._compensate = lambda *a, **kw: None
    p = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k")
    assert p["state"] == "compensating"
    gov.inject(w.db, OPERATOR, Ids().booking_deploy, redeploy=True)        # someone deployed in between
    w.gov._compensate = original
    p = w.gov.resume(OPERATOR, p["proposal_id"])
    d = w.gov.decision(OPERATOR, p["proposal_id"])
    assert p["state"] == "halted" and d["timeline"][-1]["detail"]["runbook"] == gov.RUNBOOK and w.gov.executor.calls == 1
    assert w.target()["replicas"] == 5                # not reverted over someone else's change
    with pytest.raises(gov.Refused):                  # never loops
        w.gov.resume(OPERATOR, p["proposal_id"])


def test_rollback_halts_when_not_authorized(w):
    p = w.authorized()
    gov.inject(w.db, OPERATOR, Ids().booking_deploy, fault={"kind": "database_slowdown", "factor": 4})
    real = w.gov.executor.set_replicas

    def then_kill(*a, **kw):
        out = real(*a, **kw)
        gov.set_settings(w.db, OPERATOR, w.clock.now(), kill_switch=True)
        return out

    w.gov.executor.set_replicas = then_kill
    p = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k")
    assert p["state"] == "halted" and w.target()["replicas"] == 5
    assert "kill_switch" in {r["code"] for r in w.gov.decision(OPERATOR, p["proposal_id"])["timeline"][-1]["detail"]["reasons"]}


# ------------------------------------------------------------------------- modes and actors
def test_default_mode_is_advise_and_cannot_execute():
    w = World(simulated=False)
    assert gov.get_settings(w.db, A)["mode"] == "advise" and gov.get_settings(w.db, A)["is_default"]
    p = w.propose()
    assert p["state"] == "evaluated" and p["reasons"][0]["code"] == "advise_only"
    with pytest.raises(gov.Refused) as err:
        w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k")
    assert err.value.code == "not_authorized"
    with pytest.raises(gov.Refused):
        w.gov.review(APPROVER, p["proposal_id"], decision="approve", digest=p["digest"])
    assert w.gov.executor.calls == 0
    what_if = [d for d in w.gov.decision(OPERATOR, p["proposal_id"])["policy_decisions"] if "what-if" in d["step"]]
    assert what_if and what_if[0]["decision"] == "pending_approval"
    with pytest.raises(gov.Refused):
        gov.inject(w.db, OPERATOR, Ids().booking_deploy, redeploy=True)


def test_observe_and_shadow_modes():
    w = World(simulated=False)
    gov.set_settings(w.db, OPERATOR, w.clock.now(), mode="observe")
    with pytest.raises(gov.Refused) as err:
        w.propose()
    assert err.value.code == "mode"
    gov.set_settings(w.db, OPERATOR, w.clock.now(), mode="shadow")
    p = w.propose()
    assert p["state"] == "evaluated" and p["reasons"][0]["code"] == "shadow_only" and w.gov.executor.calls == 0 and w.target()["replicas"] == 4
    # a mode change after authorization is enforced at execution time and inside the executor
    gov.set_settings(w.db, OPERATOR, w.clock.now(), mode="simulated")
    q = w.authorized()
    gov.set_settings(w.db, OPERATOR, w.clock.now(), mode="advise")
    blocked(w, w.gov.execute(OPERATOR, q["proposal_id"], idempotency_key="k"), "mode")


def test_roles_and_agents(w):
    with pytest.raises(gov.Refused):
        w.propose(who=ANALYST)
    for who in (ANALYST, AGENT, APPROVER):
        with pytest.raises(gov.Refused):
            gov.set_settings(w.db, who, w.clock.now(), mode="simulated")
    p = w.propose(who=AGENT)                          # an agent may propose …
    assert p["state"] == "pending_approval" and p["actor_kind"] == "agent"
    for who in (AGENT, OPERATOR, ANALYST):            # … but neither it nor a non-approver can approve
        with pytest.raises(gov.Refused):
            w.gov.review(who, p["proposal_id"], decision="approve", digest=p["digest"])
    p = w.gov.review(APPROVER, p["proposal_id"], decision="approve", digest=p["digest"])
    with pytest.raises(gov.Refused):
        w.gov.execute(AGENT, p["proposal_id"], idempotency_key="k")
    with pytest.raises(gov.Refused):
        w.gov.execute(APPROVER, p["proposal_id"], idempotency_key="k")
    assert w.gov.executor.calls == 0


def test_author_cannot_approve_own_proposal(w):
    import dataclasses
    both = dataclasses.replace(OPERATOR, roles=("analyst", "operator", "approver"))
    p = w.propose(who=both)
    with pytest.raises(gov.Refused) as err:
        w.gov.review(both, p["proposal_id"], decision="approve", digest=p["digest"])
    assert err.value.code == "self_approval"
    # even if such a row were forced into the store, policy does not count it
    w.db.insert("approvals", {"tenant_id": A, "proposal_id": p["proposal_id"], "approver": both.actor, "decision": "approve",
                              "digest": p["digest"], "at": w.clock.now()})
    doc, _ = gov._policy_input(w.db, gov._load(w.db, A, p["proposal_id"]), w.clock.now(), "review")
    assert pol.LocalPolicy().evaluate(doc)["decision"] == "pending_approval"


def test_rejection_and_illegal_transitions(w):
    p = w.propose()
    p = w.gov.review(APPROVER, p["proposal_id"], decision="reject", digest=p["digest"])
    assert p["state"] == "denied" and p["terminal"]
    for call in (lambda: w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k"), lambda: w.gov.cancel(OPERATOR, p["proposal_id"]),
                 lambda: w.gov.resume(OPERATOR, p["proposal_id"])):
        with pytest.raises(gov.Refused):
            call()
    row = gov._load(w.db, A, p["proposal_id"])
    for state in ("succeeded", "executing", "authorized"):
        with pytest.raises(gov.Refused):
            gov._transition(w.db, row, state, "x", w.clock.now())
    assert w.gov.executor.calls == 0


def test_aegis_adapter_is_proposal_only(w):
    adapter = pol.AegisAdapter()
    doc, _ = gov._policy_input(w.db, gov._load(w.db, A, w.propose()["proposal_id"]), w.clock.now(), "evaluate")
    request = adapter.build_request(doc)
    assert request["context"]["plan_digest"] == doc["plan_digest"] and request["action"]["type"] == "set_replicas"
    for answer in ({"decision": "ALLOW"}, {"decision": "AWAIT_APPROVAL"}, {"decision": "DENY"}, {}, None, {"decision": "allow"}):
        assert adapter.interpret(answer)["dispatch"] is False
    assert adapter.interpret({"decision": "ALLOW"})["status"] == "pending_independent_verification"


def test_cq16_and_cq17(w):
    p = w.authorized()
    gov.set_settings(w.db, OPERATOR, w.clock.now(), kill_switch=True)
    denied = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k")
    out = questions.answer(w.db, A, 16, now=w.clock.now(), decision_id=denied["proposal_id"])
    assert out["answer"]["state"] == "denied" and out["answer"]["policy_version"] == "demo-v1"
    assert {r["code"] for r in out["answer"]["why_denied"]} == {"kill_switch"} and out["answer"]["fresh_approval_required_if"]
    gov.set_settings(w.db, OPERATOR, w.clock.now(), kill_switch=False)
    ok = w.gov.execute(OPERATOR, w.authorized()["proposal_id"], idempotency_key="k2")
    out = questions.answer(w.db, A, 17, now=w.clock.now(), decision_id=ok["proposal_id"])
    assert out["answer"]["reproducible"] is True and all(out["answer"]["checks"].values()), out["answer"]
    with pytest.raises(service.NotFound):
        questions.answer(w.db, "demo-rival", 17, now=w.clock.now(), decision_id=ok["proposal_id"])


def test_verification_halts_when_the_demand_series_loses_its_points(w):
    """If demand evidence disappears between dispatch and verification the outcome is unknown: halted, never a pass, no crash."""
    p = w.propose()
    p = w.gov.review(APPROVER, p["proposal_id"], decision="approve", digest=p["digest"])
    apply = w.gov.executor.set_replicas

    def apply_then_lose_metrics(*args, **kw):
        out = apply(*args, **kw)
        w.db.execute("DELETE FROM metric_points WHERE tenant_id = ?", (A,))
        return out

    w.gov.executor.set_replicas = apply_then_lose_metrics
    done = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="exec-lost")
    assert done["state"] == "halted" and done["verification"]["status"] == "unknown" and done["verification"]["passed"] is False
