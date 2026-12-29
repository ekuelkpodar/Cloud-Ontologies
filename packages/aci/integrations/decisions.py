"""What an external decision point's answer must carry before this platform treats it as bound to a plan
(enterprise brief W12, AEGIS-T2A).

The sibling decision point, as inspected, answers ALLOW / AWAIT_APPROVAL / DENY for an intent. Such an answer says
nothing about *this* plan. This module states the binding that would be needed and refuses everything short of it:
the decision names the tenant, the plan digest, the expected state version and the step; it has not expired; its
scope is one this platform supports; it has not been presented before; and its integrity tag verifies under a key
configured for that issuer (HMAC-SHA256 from the standard library; no scheme of our own).

The sibling does not issue such decisions today, so this is a contract and a verifier, tested on fixtures only.
Even a decision that verifies does not dispatch anything: local policy and independent approval still apply.
"""

from __future__ import annotations

import hashlib
import hmac
import json

from ucio.temporal import norm_ts

from ..store.db import Database

CONTRACT = "plan-bound-decision/1"
SUPPORTED_SCOPES = ("set_replicas",)
DECISIONS = ("ALLOW", "AWAIT_APPROVAL", "DENY")
REQUIRED = ("contract", "issuer", "decision_id", "decision", "tenant", "plan_digest", "expected_version", "step", "scope", "issued_at", "expires_at", "integrity")


def canonical(decision: dict) -> bytes:
    """The bytes the integrity tag covers: every field except the tag itself, keys sorted."""
    return json.dumps({k: v for k, v in decision.items() if k != "integrity"}, sort_keys=True, separators=(",", ":")).encode()


def tag(decision: dict, key: bytes) -> str:
    return hmac.new(key, canonical(decision), hashlib.sha256).hexdigest()


def verify(db: Database, decision, *, tenant: str, plan_digest: str, expected_version: int, step: str, scope: str, now: str, keys: dict[str, bytes]) -> dict:
    """Check one decision against one plan step. Returns {"bound": bool, "refusals": [...], "dispatch": False}.
    A decision is recorded as seen only when everything else holds, so a refused one can be corrected and presented again."""
    refusals: list[str] = []
    if not isinstance(decision, dict):
        return {"bound": False, "dispatch": False, "refusals": ["malformed decision (fail closed)"]}
    missing = [k for k in REQUIRED if k not in decision]
    extra = sorted(set(decision) - set(REQUIRED))
    if missing or extra:
        return {"bound": False, "dispatch": False, "refusals": [f"schema mismatch: missing {missing}, unexpected {extra}"]}
    if decision["contract"] != CONTRACT:
        return {"bound": False, "dispatch": False, "refusals": [f"contract is {decision['contract']!r}; only {CONTRACT} is understood"]}
    key = keys.get(str(decision["issuer"]))
    if key is None:
        refusals.append("no key is configured for this issuer")
    elif not isinstance(decision["integrity"], str) or not hmac.compare_digest(tag(decision, key), decision["integrity"]):
        refusals.append("the integrity tag does not verify")
    if decision["decision"] not in DECISIONS:
        refusals.append("unknown decision value")
    if decision["tenant"] != tenant:
        refusals.append("the decision names another tenant")
    if decision["plan_digest"] != plan_digest:
        refusals.append("the decision is for a different plan digest")
    if decision["expected_version"] != expected_version:
        refusals.append("the decision is for a different state version")
    if decision["step"] != step:
        refusals.append("the decision is for a different step")
    if decision["scope"] != scope or scope not in SUPPORTED_SCOPES:
        refusals.append(f"unsupported or mismatched scope {decision['scope']!r}")
    try:
        if not norm_ts(decision["issued_at"]) <= norm_ts(now) < norm_ts(decision["expires_at"]):
            refusals.append("the decision is not valid at this time (expired or not yet issued)")
    except Exception:
        refusals.append("malformed timestamps")
    if not refusals:
        with db.transaction():
            if db.one("SELECT 1 AS x FROM external_decisions_seen WHERE tenant_id = ? AND issuer = ? AND decision_id = ?", (tenant, str(decision["issuer"]), str(decision["decision_id"]))):
                refusals.append("this decision was presented before (replay)")
            else:
                db.insert("external_decisions_seen", {"tenant_id": tenant, "issuer": str(decision["issuer"]), "decision_id": str(decision["decision_id"]),
                                                      "plan_digest": plan_digest, "seen_at": norm_ts(now)})
    bound = not refusals
    status = "refused" if not bound else {"DENY": "denied", "AWAIT_APPROVAL": "pending_external_approval", "ALLOW": "pending_local_policy_and_approval"}[decision["decision"]]
    return {"bound": bound, "status": status, "dispatch": False, "refusals": refusals,
            "note": "A bound ALLOW is one input. Local policy and an independent approval of the same digest are still required before anything is dispatched."}
