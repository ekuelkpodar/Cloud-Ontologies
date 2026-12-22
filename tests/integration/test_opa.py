"""Optional OPA lane: the real `opa` binary serves policies/replica_change.rego and must agree with the local engine.

Skipped (and reported as skipped, never as passed) when .tools/opa is absent: run scripts/get-opa.sh first.
"""

from __future__ import annotations

import copy
import socket
import subprocess
import time
import urllib.request

import pytest

from aci.governance import policy as pol
from aci.governance import service as gov
from tests.conftest import ROOT
from tests.integration.test_governance import APPROVER, OPERATOR, World, blocked

OPA = ROOT / ".tools" / "opa"
pytestmark = pytest.mark.skipif(not OPA.exists(), reason="OPA binary not downloaded (scripts/get-opa.sh)")


@pytest.fixture(scope="module")
def opa_url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([str(OPA), "run", "--server", "--addr", f"127.0.0.1:{port}", "--log-level", "error",
                             str(ROOT / "policies" / "replica_change.rego")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/health", timeout=0.2)   # noqa: S310 — loopback
                break
            except OSError:
                time.sleep(0.05)
        else:
            pytest.fail("opa did not start")
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_full_lifecycle_through_opa(opa_url):
    w = World(engine=pol.OpaPolicy(opa_url))
    p = w.propose()
    assert p["state"] == "pending_approval"
    p = w.gov.review(APPROVER, p["proposal_id"], decision="approve", digest=p["digest"])
    p = w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k")
    assert p["state"] == "succeeded" and w.gov.executor.calls == 1
    assert {d["engine"] for d in w.gov.decision(OPERATOR, p["proposal_id"])["policy_decisions"]} == {"opa"}


def test_opa_denies_and_then_goes_away(opa_url):
    w = World(engine=pol.OpaPolicy(opa_url))
    p = w.authorized()
    gov.set_settings(w.db, OPERATOR, w.clock.now(), kill_switch=True)
    blocked(w, w.gov.execute(OPERATOR, p["proposal_id"], idempotency_key="k"), "kill_switch")
    gov.set_settings(w.db, OPERATOR, w.clock.now(), kill_switch=False)
    q = w.authorized()
    w.gov.engine = pol.OpaPolicy("http://127.0.0.1:9", timeout=0.2)      # the engine disappears after approval
    blocked(w, w.gov.execute(OPERATOR, q["proposal_id"], idempotency_key="k2"), "policy_unavailable")


def test_opa_and_local_engine_agree_rule_for_rule(opa_url):
    w = World()
    p = w.authorized()
    base, _ = gov._policy_input(w.db, gov._load(w.db, "demo-freight", p["proposal_id"]), w.clock.now(), "preflight")
    local, remote = pol.LocalPolicy(), pol.OpaPolicy(opa_url)

    def mutate(path, value):
        doc = copy.deepcopy(base)
        cursor = doc
        for key in path[:-1]:
            cursor = cursor[key]
        cursor[path[-1]] = value
        return doc

    cases = [base, mutate(["kill_switch"], True), mutate(["mode"], "advise"), mutate(["requested_mode"], "approved-lab"),
             mutate(["operation"], "delete"), mutate(["plan_tenant"], "demo-rival"), mutate(["target", "uid"], "r_other"),
             mutate(["target", "cluster_scope"], "cluster/x"), mutate(["target", "namespace"], "default"), mutate(["to"], 9), mutate(["to"], 2),
             mutate(["to"], 7), mutate(["to"], 4), mutate(["headroom", "max_api_pods"], 4), mutate(["evidence", "snapshot_age_seconds"], 301),
             mutate(["evidence", "metric_age_seconds"], None), mutate(["evidence", "metric_age_seconds"], 999),
             mutate(["evidence", "experiment_ok"], False), mutate(["evidence", "sources_complete"], False), mutate(["evidence", "projection_pending"], 3),
             mutate(["now"], "2026-01-01T11:00:00.000000Z"), mutate(["stored_digest"], "sha256:0"), mutate(["state", "resource_version"], 18),
             mutate(["state", "replicas"], 5), mutate(["state", "controllers"], ["hpa"]), mutate(["state", "seconds_since_last_action"], 10),
             mutate(["actions_last_hour"], 4), mutate(["approvals"], []),
             mutate(["approvals"], [{"approver": base["proposer"], "decision": "approve", "digest": base["plan_digest"], "kind": "human"}]),
             mutate(["approvals"], [{"approver": "agent@demo-freight", "decision": "approve", "digest": base["plan_digest"], "kind": "agent"}]),
             mutate(["approvals"], [{"approver": "approver@demo-freight", "decision": "approve", "digest": "sha256:other", "kind": "human"}])]
    seen = set()
    for doc in cases:
        a, b = pol.checked(local, doc), pol.checked(remote, doc)
        assert not b["failed_closed"], b
        assert a["decision"] == b["decision"] and {r["code"] for r in a["reasons"]} == {r["code"] for r in b["reasons"]}, (a, b)
        seen.add(a["decision"])
    assert seen == {"allow", "deny", "pending_approval"}
