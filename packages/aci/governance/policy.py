"""Policy evaluation. Fail closed: a missing, malformed, timed-out or unavailable result is a denial.

Engines:
  LocalPolicy — deterministic in-process rules (the default; `policies/replica_change.rego` mirrors it rule for rule)
  OpaPolicy   — a local OPA server, optional; any transport or shape problem raises PolicyUnavailable
  AegisAdapter — proposal-only: it builds the request the sibling AEGIS PDP expects and never dispatches on its answer
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path

import yaml

from ..ingestion.envelope import Ref

DECISIONS = {"allow", "pending_approval", "deny"}
POLICY_FILE = Path(__file__).resolve().parents[3] / "policies" / "demo-policy.yaml"


class PolicyUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _policy_doc() -> dict:
    return yaml.safe_load(POLICY_FILE.read_text(encoding="utf-8"))


def tenant_policy(tenant: str) -> dict | None:
    """Trusted server policy for a tenant, with target allowlist resolved to opaque ids. None: nothing is permitted."""
    doc = _policy_doc()
    entry = doc["tenants"].get(tenant)
    if entry is None:
        return None
    out = {k: v for k, v in entry.items() if k != "targets"}
    out["target_uids"] = [Ref(**t).resource_id(tenant) for t in entry["targets"]]
    out["policy_version"] = doc["policy_version"]
    out["lab_profile_enabled"] = bool(doc.get("lab_profile_enabled"))
    return out


def default_mode() -> str:
    return _policy_doc()["default_mode"]


class LocalPolicy:
    engine = "local"

    def evaluate(self, doc: dict) -> dict:
        p, st, ev = doc["policy"], doc["state"], doc["evidence"]
        deny: list[dict] = []

        def rule(code: str, failed: bool, detail: str):
            if failed:
                deny.append({"code": code, "detail": detail})

        rule("kill_switch", bool(doc["kill_switch"]), "the kill switch is engaged")
        rule("mode", doc["mode"] != "simulated", "the tenant is not in simulated mode")
        rule("lab_disabled", doc["requested_mode"] != "simulated", "lab execution is disabled in this release")
        rule("operation", doc["operation"] not in p["allowed_operations"], "only set_replicas is permitted")
        rule("wrong_tenant", doc["tenant"] != doc["plan_tenant"], "the proposal belongs to another tenant")
        rule("unapproved_target", doc["target"]["uid"] not in p["target_uids"], "the target is not on the allowlist")
        rule("unexpected_cluster", doc["target"]["cluster_scope"] != p["cluster_scope"], "the target is in an unexpected cluster")
        rule("namespace_mismatch", doc["target"]["namespace"] != p["namespace"], "the target is in an unexpected namespace")
        b = doc["bounds"]
        rule("bounds", not (b["minimum"] <= doc["to"] <= b["maximum"]), "the requested replica count is outside the policy bounds")
        rule("step", abs(doc["to"] - doc["from"]) > b["maximum_step"], "the change exceeds the maximum step")
        rule("no_change", doc["to"] == doc["from"], "the proposal changes nothing")
        rule("insufficient_headroom", doc["to"] > doc["headroom"]["max_api_pods"], "the connection budget does not allow this many pods")
        rule("stale_snapshot", ev["snapshot_age_seconds"] > p["max_snapshot_age_seconds"], "the snapshot is older than the policy allows")
        rule("stale_metrics", ev["metric_age_seconds"] is None or ev["metric_age_seconds"] > p["max_metric_age_seconds"],
             "demand metrics are missing or too old")
        rule("stale_projection", ev.get("projection_pending", 1) > 0, "the graph read model is behind the store; rebuild or catch up first")
        rule("missing_evidence", not ev["experiment_ok"], "no successful experiment supports the change")
        rule("source_incomplete", not ev["sources_complete"], "a required source is incomplete")
        rule("expired", doc["now"] >= doc["expires_at"], "the proposal has expired")
        rule("altered_proposal", doc["plan_digest"] != doc["stored_digest"], "the stored plan no longer matches its digest")
        rule("new_deployment", st["resource_version"] != doc["expected_version"], "the target changed since the proposal was made")
        rule("state_drift", st["replicas"] != doc["from"], "the current replica count differs from the proposal")
        rule("concurrent_controller", len(st["controllers"]) > 0, "another controller owns the replica count")
        rule("cooldown", st["seconds_since_last_action"] < p["cooldown_seconds"], "the cooldown since the last action has not passed")
        rule("action_rate", doc["actions_last_hour"] >= p["max_actions_per_hour"], "the hourly action limit is reached")
        version = p["policy_version"]
        if deny:
            return {"decision": "deny", "reasons": deny, "policy_version": version}
        valid = {a["approver"] for a in doc["approvals"] if a["decision"] == "approve" and a["digest"] == doc["plan_digest"]
                 and a["kind"] == "human" and a["approver"] != doc["proposer"]}
        if len(valid) < p["required_approvals"]:
            return {"decision": "pending_approval", "policy_version": version,
                    "reasons": [{"code": "approval_required", "detail": "an independent approval is required"}]}
        return {"decision": "allow", "reasons": [], "policy_version": version}


class OpaPolicy:
    """Client of a local OPA (`opa run --server policies/`). Only loopback URLs are accepted."""
    engine = "opa"

    def __init__(self, url: str = "http://127.0.0.1:8181", timeout: float = 2.0):
        if not url.startswith(("http://127.0.0.1:", "http://localhost:")):
            raise ValueError("the OPA client only talks to a loopback address")
        self.url, self.timeout = url.rstrip("/") + "/v1/data/aci/replica/result", timeout

    def evaluate(self, doc: dict) -> dict:
        request = urllib.request.Request(self.url, data=json.dumps({"input": doc}).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:   # noqa: S310 — loopback only, checked above
                body = json.loads(response.read())
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise PolicyUnavailable(f"policy engine unreachable or unreadable ({type(exc).__name__})") from exc
        if not isinstance(body, dict) or "result" not in body:
            raise PolicyUnavailable("policy engine returned no result (undefined decision)")
        return body["result"]


def checked(engine, doc: dict) -> dict:
    """Evaluate and validate. Never returns 'allow' unless the engine said so in a well-formed result."""
    try:
        raw = engine.evaluate(doc)
    except PolicyUnavailable as exc:
        return {"decision": "deny", "policy_version": None, "engine": getattr(engine, "engine", "unknown"), "failed_closed": True,
                "reasons": [{"code": "policy_unavailable", "detail": str(exc)}]}
    except Exception as exc:   # noqa: BLE001 — any engine fault is a denial, never an allow
        return {"decision": "deny", "policy_version": None, "engine": getattr(engine, "engine", "unknown"), "failed_closed": True,
                "reasons": [{"code": "policy_unavailable", "detail": f"policy engine error ({type(exc).__name__})"}]}
    ok = (isinstance(raw, dict) and raw.get("decision") in DECISIONS and isinstance(raw.get("policy_version"), str) and raw["policy_version"]
          and isinstance(raw.get("reasons"), list) and all(isinstance(r, dict) and isinstance(r.get("code"), str) for r in raw["reasons"])
          and raw["policy_version"] == doc["policy"]["policy_version"]
          and not (raw["decision"] == "deny" and not raw["reasons"]))
    if not ok:
        return {"decision": "deny", "policy_version": None, "engine": getattr(engine, "engine", "unknown"), "failed_closed": True,
                "reasons": [{"code": "invalid_decision", "detail": "the policy result was malformed, ambiguous or for another policy version"}]}
    return {"decision": raw["decision"], "policy_version": raw["policy_version"], "engine": getattr(engine, "engine", "unknown"),
            "failed_closed": False, "reasons": [{"code": r["code"], "detail": str(r.get("detail", ""))[:300]} for r in raw["reasons"]]}


class AegisAdapter:
    """Builds the request shape of the sibling AEGIS decision point (docs/integrations). Proposal-only:
    the installed AEGIS API offers no way to bind a decision to this plan digest and state version, so nothing is
    dispatched on its answer and an approval request stays pending until verified independently."""
    engine = "aegis"
    status = "implemented but unverified (no AEGIS service is contacted)"

    def build_request(self, doc: dict) -> dict:
        return {"principal": {"id": doc["proposer"], "tenant": doc["tenant"]},
                "action": {"type": doc["operation"], "resource": doc["target"]["uid"], "parameters": {"from": doc["from"], "to": doc["to"]}},
                "context": {"plan_digest": doc["plan_digest"], "expected_version": doc["expected_version"], "mode": doc["requested_mode"],
                            "expires_at": doc["expires_at"]}}

    def interpret(self, response: dict | None) -> dict:
        """Map an AEGIS answer to a local status. ALLOW is never sufficient on its own."""
        decision = (response or {}).get("decision")
        if decision == "DENY":
            return {"status": "denied", "dispatch": False}
        if decision in ("ALLOW", "AWAIT_APPROVAL"):
            return {"status": "pending_independent_verification", "dispatch": False,
                    "reason": "an intent-level decision cannot authorize an unchecked step; local policy and approval still apply"}
        return {"status": "denied", "dispatch": False, "reason": "missing or malformed AEGIS decision (fail closed)"}
