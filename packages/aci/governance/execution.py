"""An execution plane for registered, typed operations (enterprise brief W13).

`SimulatedExecutor` in `service.py` remains the only executor the service uses. This module adds what a real
dispatch would need and keeps it disconnected:

- `OPERATIONS`: the registry. An execution capability is an entry here with bounded parameters, a risk class and
  stated verification and compensation. There is no free-form command, and nothing destructive is registered.
- `admit`: the admission conditions checked together before any dispatch. Any failed or unreadable condition
  refuses; a preview that succeeds is not permission.
- `LabScaleAdapter`: one limited, reversible operation (the replica count of an allowlisted Deployment in an
  allowlisted namespace) against an injected client. The repository constructs no client that reaches a cluster;
  the adapter is exercised with a mock only. It is disabled unless constructed with `enabled=True`, and the
  service never constructs it.

Being tested is not permission to use this on a real system.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Protocol

from ucio.temporal import norm_ts

OPERATIONS: dict[str, dict] = {
    "kubernetes.deployment.set_replicas": {
        "provider": "kubernetes", "native_type": "apps/v1 Deployment (scale subresource)", "risk_class": "low", "reversible": True,
        "parameters": {"replicas": {"type": "integer", "minimum": 1, "maximum": 50}},
        "authorization_scope": "patch on deployments/scale in one namespace; nothing else",
        "preconditions": ["target on the allowlist", "expected resource version matches", "no competing controller recorded", "kill switch off"],
        "idempotency": "the patch carries the expected resource version, so a repeat after success is refused by the API as a conflict",
        "verification": "read the scale again and compare with the requested count",
        "compensation": "set the recorded previous count, only if the current count is still the one this operation set",
    },
}
NOT_REGISTERED = ("arbitrary commands", "privilege or role changes", "traffic rerouting", "deletion of any resource", "secret access", "node or cluster changes")
MODES_THAT_DISPATCH = ("approved-lab", "bounded-lab")


class Refused(Exception):
    """The operation is not admitted or the adapter will not act."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code, self.detail = code, detail


class Uncertain(Exception):
    """The dispatch may or may not have taken effect. The caller reconciles by reading; it never retries blindly."""


def plan_digest(plan: dict) -> str:
    """Digest over the canonical plan: ordered steps, parameters, target, policy version, evidence, expiry and expected version."""
    need = ("operation", "target", "parameters", "steps", "policy_version", "evidence_ids", "expires_at", "expected_version", "tenant")
    missing = [k for k in need if k not in plan]
    if missing:
        raise Refused("plan_incomplete", f"the plan lacks {missing}")
    return hashlib.sha256(json.dumps({k: plan[k] for k in need}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def admit(plan: dict, *, principal: dict, approval: dict | None, settings: dict, policy: dict | None, state: dict | None, limits: dict, now: str,
          dispatched_in_window: int, preview: dict | None, model_basis: dict | None = None) -> dict:
    """Check every admission condition and report each. `admitted` is true only when all hold. Inputs that are
    missing or malformed count as failures."""
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    digest: str | None = None
    approval, policy, state, preview = approval or {}, policy or {}, state or {}, preview or {}      # absent reads as empty, and empty fails every check on it
    try:
        now = norm_ts(now)
        op = OPERATIONS.get(plan.get("operation", ""))
        check("operation is registered", op is not None, str(plan.get("operation")))
        digest = plan_digest(plan) if op else None
        check("principal verified for this tenant and scope", bool(principal.get("verified")) and principal.get("tenant") == plan.get("tenant")
              and plan.get("operation") in principal.get("scopes", ()), "tenant and action scope come from the verified identity")
        check("mode dispatches", settings.get("mode") in MODES_THAT_DISPATCH, f"mode is {settings.get('mode')!r}")
        check("kill switch off", settings.get("kill_switch") is False, "the kill switch must be readable and off")
        target = plan.get("target", {})
        check("target on the allowlist", (target.get("environment"), target.get("namespace"), target.get("name")) in {tuple(t) for t in limits.get("targets", ())},
              "environment, namespace and name must all match an allowlisted entry")
        if op:
            bounds = op["parameters"]["replicas"]
            replicas = plan.get("parameters", {}).get("replicas")
            check("parameters within registered bounds", isinstance(replicas, int) and not isinstance(replicas, bool) and bounds["minimum"] <= replicas <= bounds["maximum"]
                  and set(plan.get("parameters", {})) == {"replicas"}, f"replicas {replicas!r} within {bounds['minimum']}..{bounds['maximum']}, and no other parameter")
            check("risk class may run", op["risk_class"] == "low" and op["reversible"], "higher-risk or irreversible operations escalate")
        check("rate limit", dispatched_in_window < int(limits.get("max_dispatches_per_hour", 0)), f"{dispatched_in_window} dispatched in the window")
        check("plan not expired", now < norm_ts(plan.get("expires_at", "")), "the plan carries its own expiry")
        ok_approval = bool(approval) and approval.get("digest") == digest and approval.get("operation") == plan.get("operation") \
            and approval.get("approver") not in (None, plan.get("proposer")) and now < norm_ts(approval.get("expires_at", ""))
        check("independent approval of this digest", ok_approval, "bound to the exact digest and operation, by someone other than the proposer, unexpired")
        check("current policy allows", bool(policy) and policy.get("decision") == "allow" and policy.get("plan_digest") == digest and not policy.get("failed_closed"),
              "a missing, malformed or timed-out policy answer refuses")
        check("state reloaded and version unchanged", bool(state) and state.get("resource_version") == plan.get("expected_version") and not state.get("competing_controllers"),
              "authoritative state is read again; a changed version or a competing controller refuses")
        check("evidence fresh", bool(state) and state.get("evidence_age_s") is not None and state["evidence_age_s"] <= limits.get("max_evidence_age_s", 0), "evidence age within the limit")
        check("preview ran for this digest", bool(preview) and preview.get("digest") == digest and preview.get("ok") is True,
              "a dry run of the same plan succeeded; this is necessary and never sufficient")
        basis = model_basis or {}
        check("prediction rests on a validated, measured model", basis.get("supports_change_outside_simulation") is True,
              "; ".join(basis.get("reasons") or []) or "no model basis was recorded with the proposal")
    except Refused as exc:
        check("plan is complete", False, exc.detail)
    except Exception as exc:                                               # anything unreadable refuses
        check("inputs are well formed", False, type(exc).__name__)
    failed = [c["check"] for c in checks if not c["ok"]]
    return {"admitted": not failed, "failed": failed, "checks": checks, "digest": digest}


class ScaleClient(Protocol):
    """The two calls the adapter needs. Implementations are supplied by the operator of an authorized lab."""

    def read_scale(self, namespace: str, name: str) -> dict: ...                                   # {"replicas": int, "resource_version": str}
    def patch_scale(self, namespace: str, name: str, *, replicas: int, resource_version: str, dry_run: bool) -> dict: ...


@dataclass
class LabScaleAdapter:
    client: ScaleClient
    environment: str
    allowlist: frozenset[tuple[str, str]]              # (namespace, name)
    enabled: bool = False
    log: list[dict] = field(default_factory=list)      # what was done, without response bodies

    def _guard(self, namespace: str, name: str, replicas: int) -> None:
        if not self.enabled:
            raise Refused("disabled", "the lab adapter is disabled")
        if (namespace, name) not in self.allowlist:
            raise Refused("target_not_allowed", "the target is not on this adapter's allowlist")
        bounds = OPERATIONS["kubernetes.deployment.set_replicas"]["parameters"]["replicas"]
        if not isinstance(replicas, int) or isinstance(replicas, bool) or not bounds["minimum"] <= replicas <= bounds["maximum"]:
            raise Refused("out_of_bounds", "replicas outside the registered bounds")

    def preview(self, namespace: str, name: str, *, replicas: int, digest: str) -> dict:
        """A server-side dry run and the difference it would make. Changes nothing."""
        self._guard(namespace, name, replicas)
        current = self.client.read_scale(namespace, name)
        self.client.patch_scale(namespace, name, replicas=replicas, resource_version=current["resource_version"], dry_run=True)
        self.log.append({"action": "preview", "target": f"{namespace}/{name}", "digest": digest})
        return {"ok": True, "digest": digest, "diff": {"replicas": {"from": current["replicas"], "to": replicas}}, "resource_version": current["resource_version"],
                "is_permission": False}

    def dispatch(self, namespace: str, name: str, *, replicas: int, admission: dict, expected_version: str) -> dict:
        """One patch under the expected resource version. Without an admission that passed, nothing is sent."""
        self._guard(namespace, name, replicas)
        if admission.get("admitted") is not True or admission.get("failed"):
            raise Refused("not_admitted", "no dispatch without a passed admission")
        before = self.client.read_scale(namespace, name)
        if before["resource_version"] != expected_version:
            raise Refused("version_drift", "the target changed since the plan was made")
        entry = {"action": "dispatch", "target": f"{namespace}/{name}", "digest": admission.get("digest"), "from": before["replicas"], "to": replicas, "status": "sent"}
        self.log.append(entry)
        try:
            self.client.patch_scale(namespace, name, replicas=replicas, resource_version=expected_version, dry_run=False)
        except Refused:
            entry["status"] = "refused"
            raise
        except Exception as exc:
            entry["status"] = "uncertain"
            raise Uncertain(type(exc).__name__) from None
        entry["status"] = "acknowledged"
        return {"previous": before["replicas"], "requested": replicas}

    def reconcile(self, namespace: str, name: str, *, replicas: int, expected_version: str) -> dict:
        """After an uncertain dispatch: read and say what happened. Never sends the patch again."""
        now = self.client.read_scale(namespace, name)
        if now["resource_version"] == expected_version:
            return {"applied": False, "state": now, "next": "the change did not take effect; a fresh plan is required"}
        if now["replicas"] == replicas:
            return {"applied": True, "state": now, "next": "verify"}
        return {"applied": None, "state": now, "next": "halt and escalate: the target changed and does not show the requested count"}

    def verify(self, namespace: str, name: str, *, replicas: int) -> dict:
        now = self.client.read_scale(namespace, name)
        return {"ok": now["replicas"] == replicas, "observed": now["replicas"], "resource_version": now["resource_version"]}

    def compensate(self, namespace: str, name: str, *, set_by_us: int, previous: int, version_after_ours: str) -> dict:
        """Put the previous count back only if nobody changed the target since this operation did."""
        self._guard(namespace, name, previous)
        now = self.client.read_scale(namespace, name)
        if now["replicas"] != set_by_us or now["resource_version"] != version_after_ours:
            self.log.append({"action": "compensate", "target": f"{namespace}/{name}", "status": "halted"})
            return {"compensated": False, "next": "halt and escalate: another actor changed the target; its change is not overwritten"}
        self.client.patch_scale(namespace, name, replicas=previous, resource_version=now["resource_version"], dry_run=False)
        self.log.append({"action": "compensate", "target": f"{namespace}/{name}", "status": "acknowledged"})
        return {"compensated": True, "restored": previous}
