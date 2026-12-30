"""Typed proposals, lifecycle and the simulated executor (brief §10).

The only executable operation is `set_replicas` on one allow-listed Deployment, and the only executor changes
`sim_targets` — an isolated synthetic copy. Observed state (events, assertions) is never written here.
Every step reloads state and re-evaluates policy; a denial leaves the executor call count at zero.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ucio.identity import opaque_id
from ucio.temporal import add_seconds, parse_ts

from ..api import service as core
from ..api.auth import Principal
from ..store import metrics as metric_store
from ..store.db import Database
from ..twin import config as twin_config
from ..twin import experiments, scenario
from ..twin.des import simulate
from . import policy as pol

MODES = ("observe", "advise", "shadow", "simulated", "approved-lab", "bounded-lab")
MODE_PERMITS = {
    "observe": "inventory and evidence queries", "advise": "forecasts, simulations and recommendations",
    "shadow": "record what would have been done, with no mutation", "simulated": "change only an isolated synthetic state",
    "approved-lab": "one explicitly approved bounded change to a disposable local cluster (not available in this release)",
    "bounded-lab": "preauthorized actions under a scoped, time-limited lab policy (not available in this release)"}
TRANSITIONS = {
    None: {"proposed"},
    "proposed": {"simulated", "denied", "canceled", "expired"},
    "simulated": {"evaluated", "denied", "canceled", "expired"},
    "evaluated": {"pending_approval", "denied", "authorized", "expired", "canceled"},
    "pending_approval": {"authorized", "denied", "expired", "canceled"},
    "authorized": {"preflight", "denied", "expired", "canceled"},
    "preflight": {"executing", "denied", "expired", "halted"},
    "executing": {"verifying", "failed", "unknown"},
    "unknown": {"verifying", "failed", "halted"},
    "verifying": {"succeeded", "compensating", "halted"},
    "compensating": {"compensated", "halted", "failed"},
}
TERMINAL = {"denied", "succeeded", "compensated", "halted", "expired", "canceled", "failed"}
RUNBOOK = "docs/runbooks/halted-action.md"


class Refused(Exception):
    """A governance request that is not carried out. `status` is the HTTP status the API returns."""

    def __init__(self, status: int, code: str, detail: str):
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


class Bounds(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    minimum: int
    maximum: int
    maximum_step: int


class ProposalRequest(BaseModel):
    """What a client may say. Everything else in the plan is computed by the server from trusted state."""
    model_config = ConfigDict(extra="forbid", strict=True)
    scenario_id: str = Field(max_length=80)
    experiment_id: str = Field(max_length=80)
    to: int = Field(ge=0, le=1000)
    mode: str = "simulated"
    operation: str = "set_replicas"
    target_uid: str | None = Field(default=None, max_length=80)
    bounds: Bounds | None = None          # optional echo; may only be equal to or narrower than server policy
    idempotency_key: str | None = Field(default=None, max_length=120)


class SimulatedExecutor:
    """Changes only the synthetic target row, with compare-and-set on its version. Checks authority again itself."""

    def __init__(self, db: Database):
        self.db, self.calls = db, 0
        self.fail_acknowledgement = False     # test hook: apply the change, then lose the acknowledgement

    def set_replicas(self, tenant: str, target_uid: str, *, to: int, expected_version: int, change_id: str, now: str) -> dict:
        self.calls += 1
        settings = get_settings(self.db, tenant)
        policy = pol.tenant_policy(tenant)
        if settings["mode"] != "simulated" or settings["kill_switch"]:
            raise Refused(409, "executor_refused", "the executor only acts in simulated mode with the kill switch off")
        if policy is None or target_uid not in policy["target_uids"]:
            raise Refused(403, "executor_refused", "the target is not allow-listed for this tenant")
        with self.db.transaction():
            row = self.db.one("SELECT * FROM sim_targets WHERE tenant_id = ? AND target_uid = ?", (tenant, target_uid))
            if row is None or row["resource_version"] != expected_version:
                raise Refused(409, "version_conflict", "the target changed: compare-and-set failed, nothing was applied")
            self.db.execute("UPDATE sim_targets SET replicas = ?, resource_version = ?, generation = ?, last_action_at = ?, last_change_id = ? "
                            "WHERE tenant_id = ? AND target_uid = ? AND resource_version = ?",
                            (to, expected_version + 1, row["generation"] + 1, now, change_id, tenant, target_uid, expected_version))
        if self.fail_acknowledgement:
            self.fail_acknowledgement = False
            raise TimeoutError("acknowledgement lost")
        applied = target_state(self.db, tenant, target_uid)
        assert applied is not None   # the row was just compared-and-set above
        return applied


# ------------------------------------------------------------------------------------- settings
def get_settings(db: Database, tenant: str) -> dict:
    row = db.one("SELECT mode, kill_switch, updated_by, updated_at FROM governance_settings WHERE tenant_id = ?", (tenant,))
    if row is None:
        return {"mode": pol.default_mode(), "kill_switch": False, "updated_by": "default", "updated_at": None,
                "permits": MODE_PERMITS[pol.default_mode()], "is_default": True}
    return {"mode": row["mode"], "kill_switch": bool(row["kill_switch"]), "updated_by": row["updated_by"], "updated_at": row["updated_at"],
            "permits": MODE_PERMITS[row["mode"]], "is_default": False}


def set_settings(db: Database, who: Principal, now: str, *, mode: str | None = None, kill_switch: bool | None = None) -> dict:
    current = get_settings(db, who.tenant_id)
    if who.kind != "human" or not who.has("operator"):
        raise Refused(403, "forbidden", "only a human operator may change the governance mode or the kill switch")
    if mode is not None:
        if mode not in MODES:
            raise Refused(422, "unknown_mode", f"mode must be one of {list(MODES)}")
        policy = pol.tenant_policy(who.tenant_id)
        if mode in ("approved-lab", "bounded-lab") and not (policy and policy["lab_profile_enabled"]):
            raise Refused(409, "lab_disabled", "no lab profile is enabled: lab modes cannot be selected in this release")
    new_mode = mode or current["mode"]
    new_kill = current["kill_switch"] if kill_switch is None else bool(kill_switch)
    with db.transaction():
        db.execute("DELETE FROM governance_settings WHERE tenant_id = ?", (who.tenant_id,))
        db.insert("governance_settings", {"tenant_id": who.tenant_id, "mode": new_mode, "kill_switch": int(new_kill),
                                          "updated_by": who.actor, "updated_at": now})
        audit(db, who, now, action="settings", outcome="changed", detail={
            "previous": {"mode": current["mode"], "kill_switch": current["kill_switch"], "was_default": current["is_default"]},
            "new": {"mode": new_mode, "kill_switch": new_kill}})
    return get_settings(db, who.tenant_id)


def audit(db: Database, who: Principal, now: str, *, action: str, outcome: str, code: str | None = None, subject: str | None = None,
          detail: dict | None = None) -> None:
    """Append one row to the governance audit trail, chained to the tenant's previous row by hash. Never raises into
    the caller's decision path for bad detail."""
    row = {"tenant_id": who.tenant_id, "at": now, "actor": who.actor, "actor_kind": who.kind, "action": action,
           "outcome": outcome, "code": code, "subject": subject, "detail": json.dumps(detail or {}, sort_keys=True, default=str)}
    with db.transaction():
        if db.dialect == "postgresql":                  # one writer per tenant at a time, so that two rows never name the same predecessor
            db.query("SELECT pg_advisory_xact_lock(hashtext(?))", (f"audit-chain:{who.tenant_id}",))
        head = db.one("SELECT last_hash, chained_rows FROM audit_chain_heads WHERE tenant_id = ?", (who.tenant_id,))
        prev = head["last_hash"] if head else AUDIT_GENESIS
        row_hash = _audit_hash(prev, row)
        new_id = db.insert("governance_audit", row | {"prev_hash": prev, "row_hash": row_hash}, pk="id")
        if head:
            db.execute("UPDATE audit_chain_heads SET last_id = ?, last_hash = ?, chained_rows = ? WHERE tenant_id = ?",
                       (new_id, row_hash, int(head["chained_rows"]) + 1, who.tenant_id))
        else:
            db.insert("audit_chain_heads", {"tenant_id": who.tenant_id, "last_id": new_id, "last_hash": row_hash, "chained_rows": 1})


AUDIT_GENESIS = "0" * 64
_AUDIT_FIELDS = ("tenant_id", "at", "actor", "actor_kind", "action", "outcome", "code", "subject", "detail")


def _audit_hash(prev: str, row: dict) -> str:
    return hashlib.sha256(json.dumps([prev, *(row[k] for k in _AUDIT_FIELDS)], separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def audit_integrity(db: Database, tenant: str, checkpoint: tuple[int, str] | None = None) -> dict:
    """Recompute the tenant's audit chain and say where it first fails, if it does. Reads only.

    `checkpoint` is a (row, hash) pair that the caller noted earlier, from `head` in an earlier answer, and kept
    somewhere this database cannot reach. A chain rebuilt after a rewrite is consistent with itself but gives a
    different hash at that row, so the comparison shows a rewrite that the chain alone cannot."""
    rows = db.query(f"SELECT id, {', '.join(_AUDIT_FIELDS)}, prev_hash, row_hash FROM governance_audit WHERE tenant_id = ? ORDER BY id", (tenant,))
    head = db.one("SELECT last_id, last_hash, chained_rows FROM audit_chain_heads WHERE tenant_id = ?", (tenant,))
    unchained = chained = 0
    prev, first_break = AUDIT_GENESIS, None
    at_checkpoint: dict | None = None if checkpoint is None else {"row": checkpoint[0], "matches": False, "problem": "no row with that number is in this tenant's trail"}
    for row in rows:
        if checkpoint is not None and row["id"] == checkpoint[0]:
            same = row["row_hash"] is not None and row["row_hash"] == checkpoint[1].lower()
            at_checkpoint = {"row": row["id"], "matches": same,
                             "problem": None if same else "the row has a different hash than the one noted: it or an earlier row was rewritten after the note was taken"}
        if row["row_hash"] is None:
            if chained and first_break is None:
                first_break = {"row": row["id"], "problem": "a row without a hash follows rows that have one"}
            unchained += 1
            continue
        chained += 1
        if first_break is None:
            if row["prev_hash"] != prev:
                first_break = {"row": row["id"], "problem": "this row does not follow the row before it: a row was removed, inserted or reordered"}
            elif _audit_hash(prev, row) != row["row_hash"]:
                first_break = {"row": row["id"], "problem": "this row's content does not match its hash: it was changed after it was written"}
        prev = row["row_hash"]
    if first_break is None and (head is not None or chained):
        if head is None or head["last_hash"] != prev or int(head["chained_rows"]) != chained:
            first_break = {"row": rows[-1]["id"] if rows else None, "problem": "the end of the trail does not match its recorded head: the newest rows were removed or the head was changed"}
    newest = next((r for r in reversed(rows) if r["row_hash"] is not None), None)
    return {"rows": len(rows), "chained_rows": chained, "rows_without_a_hash": unchained, "intact": first_break is None, "first_break": first_break,
            "head": None if newest is None else {"row": newest["id"], "hash": newest["row_hash"]}, "checkpoint": at_checkpoint,
            "method": "SHA-256 over the previous row's hash and this row's fields, per tenant",
            "limits": ["Rows written before the chain existed have no hash and are not covered.",
                       "This shows tampering to a reader; it does not prevent it. Someone able to rewrite the whole table and its head row can rebuild a consistent chain.",
                       "The head is stored in the same database. Nothing here signs it or stores it elsewhere: a rewrite of the whole chain is caught only "
                       "if someone noted `head` earlier, kept it outside this database and passes it back as a checkpoint.",
                       "A checkpoint that matches says the rows up to it are as they were when it was noted. It says nothing about rows written after it."]}


def audit_trail(db: Database, tenant: str, limit: int = 100) -> list[dict]:
    rows = db.query("SELECT id, at, actor, actor_kind, action, outcome, code, subject, detail FROM governance_audit WHERE tenant_id = ? "
                    "ORDER BY id DESC LIMIT ?", (tenant, max(1, min(int(limit), 500))))
    return [r | {"detail": json.loads(r["detail"])} for r in rows]


# --------------------------------------------------------------------------------- sim targets
def target_state(db: Database, tenant: str, target_uid: str) -> dict | None:
    row = db.one("SELECT * FROM sim_targets WHERE tenant_id = ? AND target_uid = ?", (tenant, target_uid))
    if row is None:
        return None
    return {"target_uid": row["target_uid"], "cluster_scope": row["cluster_scope"], "namespace": row["namespace"], "replicas": row["replicas"],
            "resource_version": row["resource_version"], "generation": row["generation"], "controllers": json.loads(row["controllers"]),
            "last_action_at": row["last_action_at"], "last_change_id": row["last_change_id"],
            "fault": json.loads(row["fault"]) if row["fault"] else None, "seeded_from": row["seeded_from"],
            "kind": "isolated synthetic copy (not the observed Deployment)"}


def _seed_target(db: Database, tenant: str, target_uid: str, snapshot: dict) -> dict | None:
    """Copy the Deployment's observed facts at the snapshot into the synthetic state, once."""
    existing = target_state(db, tenant, target_uid)
    if existing is not None:
        return existing
    try:
        detail = core.resource_detail(db, tenant, target_uid, snapshot["as_of"], snapshot["known_at"])
    except core.NotFound:
        return None
    attrs = (detail.get("resource") or {}).get("attributes") or {}
    res = db.one("SELECT scope, canonical_class FROM resources WHERE tenant_id = ? AND resource_id = ?", (tenant, target_uid))
    if res is None or res["canonical_class"] != "Deployment" or attrs.get("spec_replicas") is None:
        return None
    db.insert("sim_targets", {"tenant_id": tenant, "target_uid": target_uid, "cluster_scope": res["scope"], "namespace": attrs.get("namespace") or "",
                              "replicas": int(attrs["spec_replicas"]), "resource_version": int(attrs.get("resource_version") or 0),
                              "generation": int(attrs.get("generation") or 0), "controllers": "[]", "seeded_from": snapshot["snapshot_id"]})
    return target_state(db, tenant, target_uid)


def inject(db: Database, who: Principal, target_uid: str, *, fault: dict | None = None, controllers: list[str] | None = None,
           redeploy: bool = False) -> dict:
    """Change the synthetic environment for a test or the demo: a verification fault, another controller, or a new deployment."""
    if not who.has("operator"):
        raise Refused(403, "forbidden", "role 'operator' is required")
    if get_settings(db, who.tenant_id)["mode"] != "simulated":
        raise Refused(409, "mode", "the synthetic environment can only be changed in simulated mode")
    state = target_state(db, who.tenant_id, target_uid)
    if state is None:
        raise core.NotFound("simulated target not found")
    if fault is not None:
        if set(fault) - {"kind", "factor", "concurrent_deployment"} or fault.get("kind") not in ("database_slowdown", "none") \
                or not isinstance(fault.get("concurrent_deployment", False), bool):
            raise Refused(422, "invalid_fault", "fault must be {kind: database_slowdown, factor, concurrent_deployment?} or {kind: none}")
        if fault["kind"] != "none" and not (1 <= float(fault.get("factor", 1)) <= 20):
            raise Refused(422, "invalid_fault", "factor must be in [1, 20]")
        db.execute("UPDATE sim_targets SET fault = ? WHERE tenant_id = ? AND target_uid = ?",
                   (None if fault["kind"] == "none" else json.dumps(fault, sort_keys=True), who.tenant_id, target_uid))
    if controllers is not None:
        if not all(isinstance(c, str) and len(c) <= 40 for c in controllers) or len(controllers) > 5:
            raise Refused(422, "invalid_controllers", "controllers must be up to five short names")
        db.execute("UPDATE sim_targets SET controllers = ? WHERE tenant_id = ? AND target_uid = ?", (json.dumps(controllers), who.tenant_id, target_uid))
    if redeploy:
        db.execute("UPDATE sim_targets SET resource_version = resource_version + 1, generation = generation + 1, last_change_id = ? "
                   "WHERE tenant_id = ? AND target_uid = ?", ("external-deployment", who.tenant_id, target_uid))
    updated = target_state(db, who.tenant_id, target_uid)
    assert updated is not None   # existence was checked above; nothing here deletes the target
    return updated


# ------------------------------------------------------------------------------------ helpers
def _digest(plan: dict) -> str:
    return core.sha256(plan)


def _load(db: Database, tenant: str, proposal_id: str) -> dict:
    row = db.one("SELECT * FROM proposals WHERE tenant_id = ? AND proposal_id = ?", (tenant, proposal_id))
    if row is None:
        raise core.NotFound("proposal not found")
    row["plan"] = json.loads(row["plan"])
    row["verification"] = json.loads(row["verification"]) if row["verification"] else None
    return row


def _transition(db: Database, row: dict, to_state: str, actor: str, now: str, detail: dict | None = None) -> None:
    """Compare-and-set on the stored state; an illegal or concurrent transition raises and changes nothing."""
    if to_state not in TRANSITIONS.get(row["state"], set()):
        raise Refused(409, "illegal_transition", f"'{row['state']}' cannot become '{to_state}'")
    with db.transaction():
        current = db.scalar("SELECT state FROM proposals WHERE tenant_id = ? AND proposal_id = ?", (row["tenant_id"], row["proposal_id"]))
        if current != row["state"]:
            raise Refused(409, "concurrent_update", "the proposal changed state concurrently; reload and retry")
        db.execute("UPDATE proposals SET state = ? WHERE tenant_id = ? AND proposal_id = ? AND state = ?",
                   (to_state, row["tenant_id"], row["proposal_id"], row["state"]))
        db.insert("proposal_transitions", {"tenant_id": row["tenant_id"], "proposal_id": row["proposal_id"], "from_state": row["state"],
                                           "to_state": to_state, "actor": actor, "at": now, "detail": json.dumps(detail or {}, sort_keys=True, default=str)})
    row["state"] = to_state


def _seconds(a: str, b: str) -> float:
    return (parse_ts(a) - parse_ts(b)).total_seconds()


def _evidence(db: Database, tenant: str, plan: dict, now: str) -> dict:
    """Reload what the proposal rests on. Nothing is trusted from the request."""
    out: dict[str, Any] = {"experiment_ok": False, "sources_complete": False, "snapshot_age_seconds": float("inf"), "metric_age_seconds": None, "notes": []}
    try:
        sc = scenario.resolve(db, tenant, plan["scenario_id"])
        exp = experiments.get(db, tenant, plan["experiment_id"], include_series=False)
    except core.NotFound:
        out["notes"].append("the scenario or experiment does not exist for this tenant")
        out["snapshot_age_seconds"] = 1e12
        return out
    out["snapshot_age_seconds"] = _seconds(now, sc["snapshot"]["known_at"])
    ok = exp["status"] == "succeeded" and exp["scenario_id"] == plan["scenario_id"] and exp["manifest"] is not None
    if ok and exp["kind"] == "plan-comparison":
        rec = exp["result"].get("recommendation")
        ok = bool(rec) and exp["result"]["decision"] == "recommend" and (
            plan["from"] < plan["to"] <= rec["target_replicas"] or plan["from"] > plan["to"] >= rec["target_replicas"])
        if not ok:
            out["notes"].append("the plan comparison does not recommend a change in this direction")
    elif ok and exp["kind"] == "run":
        ok = bool(exp["result"]["summary"]["accept_slo_met"] and exp["result"]["summary"]["confirmation_slo_met"])
    elif ok:
        ok = exp["result"].get("cheapest_feasible") is not None
    out["experiment_ok"] = bool(ok)
    out["experiment_result_digest"] = (exp["manifest"] or {}).get("result_digest")
    out["sources_complete"] = not sc["missing_graph_inputs"]
    # Store rows not yet applied to the graph read model. Anything that reads the projection would be behind by these.
    out["projection_pending"] = db.scalar(
        "SELECT COUNT(*) FROM outbox WHERE seq > COALESCE((SELECT last_outbox_seq FROM projection_checkpoints WHERE projection = 'graph'), 0)")
    out["graph_evidence"] = sorted({a for f in sc["graph_inputs"].values() for a in f["evidence"]})
    # A source the evidence comes from must have finished its last scan of every kind: an interrupted, throttled,
    # refused or failed scan means that source's picture may be missing records. Sources that push records and are
    # never scanned (the service catalog) have no coverage rows and are not judged here.
    if out["graph_evidence"]:
        marks = ",".join("?" * len(out["graph_evidence"]))
        sources = [r["source"] for r in db.query(
            f"SELECT DISTINCT source FROM assertions WHERE tenant_id = ? AND assertion_id IN ({marks})", (tenant, *out["graph_evidence"]))]
        unfinished = [] if not sources else db.query(
            "SELECT source, native_kind, status FROM source_coverage WHERE tenant_id = ? AND status <> 'complete' AND source IN "
            f"({','.join('?' * len(sources))}) ORDER BY source, native_kind", (tenant, *sources))
        if unfinished:
            out["sources_complete"] = False
            out["notes"].append("unfinished scans: " + "; ".join(f"{u['source']} {u['native_kind']} ({u['status']})" for u in unfinished[:5]))
    fresh = [f for f in metric_store.freshness(db, tenant, now) if f["name"] == experiments.DEMAND_SERIES]
    out["metric_age_seconds"] = min((f["age_seconds"] for f in fresh if f["age_seconds"] is not None), default=None)
    out["max_api_pods"] = sc["connection_budget"]["max_api_pods"]
    out["config"] = sc["config"]
    return out


def _policy_input(db: Database, row: dict, now: str, step: str) -> tuple[dict, dict]:
    tenant, plan = row["tenant_id"], row["plan"]
    policy = pol.tenant_policy(tenant) or {"allowed_operations": [], "target_uids": [], "cluster_scope": None, "namespace": None,
                                          "required_approvals": 10**6, "cooldown_seconds": 10**9, "max_actions_per_hour": 0,
                                          "max_snapshot_age_seconds": 0, "max_metric_age_seconds": 0, "policy_version": "none",
                                          "lab_profile_enabled": False}
    settings = get_settings(db, tenant)
    state = target_state(db, tenant, plan["target_uid"]) or {"replicas": None, "resource_version": None, "controllers": ["unknown"],
                                                             "last_action_at": None, "cluster_scope": None, "namespace": None}
    ev = _evidence(db, tenant, plan, now)
    hour_ago = add_seconds(now, -3600)
    actions = db.scalar("SELECT COUNT(*) FROM executions WHERE tenant_id = ? AND at > ? AND proposal_id IN "
                        "(SELECT proposal_id FROM proposals WHERE tenant_id = ?)", (tenant, hour_ago, tenant))
    compensation = step == "compensate"
    doc = {
        "step": step, "tenant": tenant, "plan_tenant": plan["tenant_id"], "proposer": row["created_by"], "mode": settings["mode"],
        "requested_mode": plan["mode"], "kill_switch": settings["kill_switch"], "operation": plan["operation"],
        "target": {"uid": plan["target_uid"], "cluster_scope": state["cluster_scope"], "namespace": state["namespace"]},
        "from": plan["to"] if compensation else plan["from"], "to": plan["compensation"]["to"] if compensation else plan["to"],
        "bounds": plan["bounds"], "headroom": {"max_api_pods": ev.get("max_api_pods", 0)},
        "evidence": {"experiment_ok": ev["experiment_ok"], "sources_complete": ev["sources_complete"],
                     "snapshot_age_seconds": 0 if compensation else min(ev["snapshot_age_seconds"], 1e12),
                     "metric_age_seconds": ev["metric_age_seconds"],
                     "projection_pending": 0 if compensation else ev.get("projection_pending", 1)},
        "now": now, "expires_at": "9999-12-31T00:00:00.000000Z" if compensation else plan["expires_at"],
        "plan_digest": _digest(plan), "stored_digest": row["digest"],
        "expected_version": (row.get("applied_version") if compensation else int(plan["expected_version"])),
        "state": {"replicas": state["replicas"], "resource_version": state["resource_version"], "controllers": state["controllers"],
                  "seconds_since_last_action": 1e12 if (compensation or not state["last_action_at"]) else _seconds(now, state["last_action_at"])},
        "actions_last_hour": 0 if compensation else actions,
        "approvals": [{"approver": a["approver"], "decision": a["decision"], "digest": a["digest"],
                       "kind": "human" if not a["approver"].startswith("agent@") else "agent"}
                      for a in db.query("SELECT * FROM approvals WHERE tenant_id = ? AND proposal_id = ? ORDER BY at, approver", (tenant, row["proposal_id"]))],
        "policy": {k: policy[k] for k in ("allowed_operations", "target_uids", "cluster_scope", "namespace", "required_approvals",
                                          "cooldown_seconds", "max_actions_per_hour", "max_snapshot_age_seconds", "max_metric_age_seconds",
                                          "policy_version")},
    }
    return doc, ev


def _decide(db: Database, engine, row: dict, now: str, step: str) -> tuple[dict, dict]:
    doc, ev = _policy_input(db, row, now, step)
    result = pol.checked(engine, doc)
    db.insert("policy_decisions", {"tenant_id": row["tenant_id"], "proposal_id": row["proposal_id"], "step": step, "engine": result["engine"],
                                   "policy_version": result["policy_version"], "decision": result["decision"],
                                   "reasons": json.dumps(result["reasons"], sort_keys=True), "input_digest": core.sha256(doc), "at": now})
    return result, ev


# ------------------------------------------------------------------------------------ service
def model_basis(db: Database, tenant: str, config: dict, to_replicas: int) -> dict:
    """What stands behind the prediction a proposal rests on, recorded when the proposal is made.

    The calibration gate is asked about the tenant's newest validated twin model (else its newest model, else
    none) at the scenario's peak arrival rate and the proposed replica count. The answer is evidence for the
    approver. It blocks nothing in simulated mode, where no system is changed; the execution plane refuses any
    change outside simulation unless the gate allows it.
    """
    from ..twin import calibrate
    try:
        peak = max(float(seg["rate_rps"]) for seg in config["workload"]["segments"])
    except (KeyError, TypeError, ValueError):
        peak = None
    models = calibrate.listing(db, tenant)
    chosen = next((m for m in reversed(models) if m["state"] == "validated"), models[-1] if models else None)
    found = calibrate.get(db, tenant, chosen["model_id"]) if chosen else None
    if peak is None:
        gate = {"high_risk_recommendations_allowed": False, "reasons": ["the scenario states no arrival rate to check a model against"]}
    else:
        gate = calibrate.gate(found["report"] if found else None, arrival_rate_rps=peak, api_pods=to_replicas, heldout=found["heldout"] if found else None)
    return {"model_id": found["model_id"] if found else None, "model_state": found["state"] if found else "uncalibrated", "data_origin": found["data_origin"] if found else None,
            "checked_at": {"arrival_rate_rps": peak, "api_pods": to_replicas},
            "supports_change_outside_simulation": gate["high_risk_recommendations_allowed"], "reasons": gate["reasons"],
            "meaning": "The twin's prediction is a simulation result. Unless this says the model supports a change outside simulation, "
                       "the prediction is not evidence about a real system."}


class Governance:
    def __init__(self, db: Database, clock, engine=None, executor: SimulatedExecutor | None = None):
        self.db, self.clock = db, clock
        self.engine = engine or pol.LocalPolicy()
        self.executor = executor or SimulatedExecutor(db)

    # -- proposals ---------------------------------------------------------------------------
    def propose(self, who: Principal, request: ProposalRequest) -> dict:
        db, tenant, now = self.db, who.tenant_id, self.clock.now()
        if not who.has("operator"):
            raise Refused(403, "forbidden", "role 'operator' is required to make a proposal")
        settings = get_settings(db, tenant)
        if settings["mode"] == "observe":
            raise Refused(409, "mode", "observe mode permits inventory and evidence queries only")
        if request.operation != "set_replicas":
            raise Refused(422, "operation", "the only typed operation is set_replicas")
        if request.mode not in MODES:
            raise Refused(422, "unknown_mode", f"mode must be one of {list(MODES)}")
        if request.idempotency_key:
            prior = db.one("SELECT proposal_id, plan FROM proposals WHERE tenant_id = ? AND idempotency_key = ?", (tenant, request.idempotency_key))
            if prior:
                plan = json.loads(prior["plan"])
                if (plan["scenario_id"], plan["experiment_id"], plan["to"], plan["mode"]) != (request.scenario_id, request.experiment_id, request.to, request.mode):
                    raise Refused(409, "idempotency_conflict", "this idempotency key was used for a different proposal")
                return self.get(who, prior["proposal_id"]) | {"idempotent_replay": True}
        sc = scenario.resolve(db, tenant, request.scenario_id)                    # NotFound across tenants
        experiments.get(db, tenant, request.experiment_id, include_series=False)  # NotFound across tenants
        policy = pol.tenant_policy(tenant)
        target_uid = request.target_uid or sc["target"]["deployment_id"]
        if policy is None or target_uid is None:
            raise Refused(403, "unapproved_target", "no executable target is configured for this tenant")
        api = sc["config"]["api"]
        bounds = {"minimum": api["min_replicas"], "maximum": api["max_replicas"], "maximum_step": api["max_step"]}
        if request.bounds is not None:
            asked = request.bounds.model_dump()
            if asked["minimum"] < bounds["minimum"] or asked["maximum"] > bounds["maximum"] or asked["maximum_step"] > bounds["maximum_step"]:
                raise Refused(422, "bounds_widened", "bounds come from server policy and cannot be widened by a request")
            if asked["minimum"] > asked["maximum"] or asked["maximum_step"] < 1:
                raise Refused(422, "bounds_invalid", "bounds are inconsistent")
            bounds = asked
        state = _seed_target(db, tenant, target_uid, sc["snapshot"])
        if state is None:
            raise Refused(403, "unapproved_target", "the target is not a known Deployment of this tenant")
        count = db.scalar("SELECT COUNT(*) FROM proposals WHERE tenant_id = ?", (tenant,))
        plan = {
            "proposal_id": opaque_id("p", tenant, request.scenario_id, request.experiment_id, str(request.to), now, str(count)),
            "tenant_id": tenant, "mode": request.mode, "snapshot_id": sc["snapshot"]["snapshot_id"], "scenario_id": request.scenario_id,
            "experiment_id": request.experiment_id, "target_uid": target_uid, "expected_version": str(state["resource_version"]),
            "operation": "set_replicas", "from": state["replicas"], "to": request.to, "bounds": bounds,
            "issued_at": now, "expires_at": add_seconds(now, policy["proposal_ttl_seconds"]), "policy_version": policy["policy_version"],
            "verification": {"window_seconds": policy["verification"]["window_seconds"], "p95_limit_ms": sc["config"]["slo"]["accept_p95_ms"]},
            "compensation": {"operation": "set_replicas", "to": state["replicas"]},
        }
        row = {"tenant_id": tenant, "proposal_id": plan["proposal_id"], "plan": plan, "digest": _digest(plan), "state": None,
               "created_by": who.actor}
        basis = model_basis(db, tenant, sc["config"], request.to)
        with db.transaction():
            db.insert("proposals", {"tenant_id": tenant, "proposal_id": plan["proposal_id"], "plan": core.canonical_json(plan), "digest": row["digest"],
                                    "state": "proposed", "created_by": who.actor, "actor_kind": who.kind, "created_at": now,
                                    "idempotency_key": request.idempotency_key})
            db.insert("proposal_transitions", {"tenant_id": tenant, "proposal_id": plan["proposal_id"], "from_state": None, "to_state": "proposed",
                                               "actor": who.actor, "at": now,
                                               "detail": json.dumps({"digest": row["digest"], "actor_kind": who.kind, "tenant_mode": settings["mode"], "model_basis": basis})})
        row["state"] = "proposed"
        self._evaluate(row, who.actor, now)
        return self.get(who, plan["proposal_id"])

    def _evaluate(self, row: dict, actor: str, now: str) -> None:
        db = self.db
        doc, ev = _policy_input(db, row, now, "evaluate")
        if not ev["experiment_ok"]:
            _transition(db, row, "denied", actor, now, {"reasons": [{"code": "missing_evidence", "detail": "; ".join(ev["notes"]) or
                                                                     "no successful experiment supports the change"}]})
            db.insert("policy_decisions", {"tenant_id": row["tenant_id"], "proposal_id": row["proposal_id"], "step": "simulate", "engine": "precheck",
                                           "policy_version": None, "decision": "deny",
                                           "reasons": json.dumps([{"code": "missing_evidence", "detail": "; ".join(ev["notes"])}]),
                                           "input_digest": core.sha256(doc), "at": now})
            return
        _transition(db, row, "simulated", actor, now, {"experiment_id": row["plan"]["experiment_id"],
                                                       "experiment_result_digest": ev.get("experiment_result_digest"),
                                                       "graph_evidence": ev.get("graph_evidence", [])})
        mode = get_settings(db, row["tenant_id"])["mode"]
        _transition(db, row, "evaluated", actor, now, {} if mode not in ("advise", "shadow") else {"reasons": [{
            "code": f"{mode}_only", "detail": f"the tenant is in {mode} mode: this is a recorded recommendation and cannot be executed"}]})
        if mode in ("advise", "shadow"):
            # advise: a recommendation only. shadow: record what would have been decided. Neither can be executed.
            shadow_doc = {**doc, "mode": "simulated"}
            would = pol.checked(self.engine, shadow_doc)
            db.insert("policy_decisions", {"tenant_id": row["tenant_id"], "proposal_id": row["proposal_id"], "step": f"evaluate ({mode}: what-if)",
                                           "engine": would["engine"], "policy_version": would["policy_version"], "decision": would["decision"],
                                           "reasons": json.dumps(would["reasons"], sort_keys=True), "input_digest": core.sha256(shadow_doc), "at": now})
            return
        result, _ = _decide(db, self.engine, row, now, "evaluate")
        target = {"deny": "denied", "pending_approval": "pending_approval", "allow": "authorized"}[result["decision"]]
        _transition(db, row, target, actor, now, {"reasons": result["reasons"], "policy_version": result["policy_version"],
                                                  "failed_closed": result["failed_closed"]})

    def review(self, who: Principal, proposal_id: str, *, decision: str, digest: str) -> dict:
        db, now = self.db, self.clock.now()
        row = _load(db, who.tenant_id, proposal_id)
        if who.kind != "human" or not who.has("approver"):
            raise Refused(403, "forbidden", "only a human with role 'approver' may review")
        if who.actor == row["created_by"]:
            raise Refused(403, "self_approval", "a proposal cannot be reviewed by its author")
        if decision not in ("approve", "reject"):
            raise Refused(422, "decision", "decision must be approve or reject")
        if row["state"] != "pending_approval":
            raise Refused(409, "not_pending", f"the proposal is '{row['state']}', not pending approval")
        if digest != row["digest"] or _digest(row["plan"]) != row["digest"]:
            raise Refused(409, "digest_mismatch", "the review is bound to a different plan digest: the plan changed or the digest is wrong")
        if now >= row["plan"]["expires_at"]:
            _transition(db, row, "expired", who.actor, now, {"reason": "expired before review"})
            raise Refused(409, "expired", "the proposal expired before it was reviewed")
        if db.one("SELECT 1 AS x FROM approvals WHERE tenant_id = ? AND proposal_id = ? AND approver = ?", (who.tenant_id, proposal_id, who.actor)):
            raise Refused(409, "duplicate_review", "this reviewer already reviewed the proposal")
        db.insert("approvals", {"tenant_id": who.tenant_id, "proposal_id": proposal_id, "approver": who.actor, "decision": decision,
                                "digest": digest, "at": now})
        if decision == "reject":
            _transition(db, row, "denied", who.actor, now, {"reasons": [{"code": "rejected", "detail": "rejected by the reviewer"}]})
        else:
            result, _ = _decide(db, self.engine, row, now, "review")
            if result["decision"] == "allow":
                _transition(db, row, "authorized", who.actor, now, {"policy_version": result["policy_version"], "bound_to_digest": digest})
            elif result["decision"] == "deny":
                _transition(db, row, "denied", who.actor, now, {"reasons": result["reasons"], "failed_closed": result["failed_closed"]})
        return self.get(who, proposal_id)

    def cancel(self, who: Principal, proposal_id: str) -> dict:
        row = _load(self.db, who.tenant_id, proposal_id)
        if not who.has("operator"):
            raise Refused(403, "forbidden", "role 'operator' is required")
        _transition(self.db, row, "canceled", who.actor, self.clock.now(), {})
        return self.get(who, proposal_id)

    # -- execution ---------------------------------------------------------------------------
    def execute(self, who: Principal, proposal_id: str, *, idempotency_key: str) -> dict:
        db, now, tenant = self.db, self.clock.now(), who.tenant_id
        row = _load(db, tenant, proposal_id)
        if who.kind != "human" or not who.has("operator"):
            raise Refused(403, "forbidden", "only a human operator may request execution")
        if not idempotency_key or len(idempotency_key) > 120:
            raise Refused(422, "idempotency_key", "a one-time Idempotency-Key is required to execute")
        done = db.one("SELECT idempotency_key FROM executions WHERE tenant_id = ? AND proposal_id = ? AND step = 'apply'", (tenant, proposal_id))
        if done is not None:    # a repeated request never dispatches again, whatever key it carries
            return self.get(who, proposal_id) | {"idempotent_replay": True, "note": "this proposal was already dispatched once; nothing was repeated"}
        if db.one("SELECT 1 AS x FROM executions WHERE tenant_id = ? AND idempotency_key = ?", (tenant, idempotency_key)):
            raise Refused(409, "idempotency_conflict", "this idempotency key was already used for another execution")
        if row["state"] != "authorized":
            raise Refused(409, "not_authorized", f"the proposal is '{row['state']}'; only an authorized proposal can be executed")
        if now >= row["plan"]["expires_at"]:
            _transition(db, row, "expired", who.actor, now, {"reason": "authorization expired before execution"})
            raise Refused(409, "expired", "the authorization expired; create a fresh proposal")
        _transition(db, row, "preflight", who.actor, now, {})
        result, ev = _decide(db, self.engine, row, now, "preflight")
        if result["decision"] != "allow":
            reasons = result["reasons"] if result["decision"] == "deny" else [{"code": "approval_invalid", "detail": "the approval no longer covers this plan"}]
            _transition(db, row, "denied", who.actor, now, {"reasons": reasons, "failed_closed": result["failed_closed"], "executor_calls": 0})
            return self.get(who, proposal_id)
        plan = row["plan"]
        before = target_state(db, tenant, plan["target_uid"])
        with db.transaction():
            db.insert("executions", {"tenant_id": tenant, "proposal_id": proposal_id, "step": "apply", "idempotency_key": idempotency_key,
                                     "status": "dispatched", "before_state": json.dumps(before, sort_keys=True), "at": now})
        _transition(db, row, "executing", who.actor, now, {"before": before})
        try:
            after = self.executor.set_replicas(tenant, plan["target_uid"], to=plan["to"], expected_version=int(plan["expected_version"]),
                                               change_id=f"{proposal_id}:apply", now=now)
        except Refused as exc:
            _transition(db, row, "failed", who.actor, now, {"reason": exc.code, "detail": exc.detail, "applied": False})
            return self.get(who, proposal_id)
        except Exception as exc:   # noqa: BLE001 — outcome unknown: reconcile before anything else
            _transition(db, row, "unknown", who.actor, now, {"reason": f"no acknowledgement ({type(exc).__name__})"})
            return self.get(who, proposal_id)
        self._applied(row, "apply", after, who.actor, now)
        self._verify(row, who.actor, now)
        return self.get(who, proposal_id)

    def _applied(self, row: dict, step: str, after: dict, actor: str, now: str) -> None:
        self.db.execute("UPDATE executions SET status = 'applied', after_state = ? WHERE tenant_id = ? AND proposal_id = ? AND step = ?",
                        (json.dumps(after, sort_keys=True), row["tenant_id"], row["proposal_id"], step))
        if step == "apply":
            _transition(self.db, row, "verifying", actor, now, {"after": after})

    def resume(self, who: Principal, proposal_id: str) -> dict:
        """Continue after a restart or a lost acknowledgement. Actual state is reconciled first; an operation that was
        already applied is never repeated."""
        db, now, tenant = self.db, self.clock.now(), who.tenant_id
        row = _load(db, tenant, proposal_id)
        if not who.has("operator"):
            raise Refused(403, "forbidden", "role 'operator' is required")
        plan = row["plan"]
        state = target_state(db, tenant, plan["target_uid"])
        if row["state"] in ("unknown", "executing"):
            if state and state["last_change_id"] == f"{proposal_id}:apply" and state["replicas"] == plan["to"]:
                _transition(db, row, "unknown", who.actor, now, {"reason": "restart while executing"}) if row["state"] == "executing" else None
                self._applied(row, "apply", state, who.actor, now)          # applied before the acknowledgement was lost: do not repeat
                self._verify(row, who.actor, now)
            else:
                if row["state"] == "executing":
                    _transition(db, row, "unknown", who.actor, now, {"reason": "restart while executing"})
                _transition(db, row, "failed", who.actor, now, {"reason": "reconciled: the change was not applied; a fresh proposal is required",
                                                                "applied": False, "state": state})
        elif row["state"] == "verifying":
            self._verify(row, who.actor, now)
        elif row["state"] == "compensating":
            self._compensate(row, who.actor, now, resumed=True)
        else:
            raise Refused(409, "nothing_to_resume", f"a proposal in state '{row['state']}' has nothing to resume")
        return self.get(who, proposal_id)

    def _verify(self, row: dict, actor: str, now: str) -> None:
        """Measure after readiness, on the twin: the synthetic target at its new replica count against current demand."""
        db, tenant, plan = self.db, row["tenant_id"], row["plan"]
        state = target_state(db, tenant, plan["target_uid"])
        ev = _evidence(db, tenant, plan, now)
        demand = None
        for series in metric_store.freshness(db, tenant, now):      # freshest point over every demand series of the tenant
            if series["name"] != experiments.DEMAND_SERIES:
                continue
            point = db.one("SELECT value, ts FROM metric_points WHERE tenant_id = ? AND series_id = ? ORDER BY ts DESC LIMIT 1",
                           (tenant, series["series_id"]))
            if point is not None and (demand is None or point["ts"] > demand["ts"]):
                demand = point
        if state is None or "config" not in ev or ev["metric_age_seconds"] is None or demand is None:
            verification = {"status": "unknown", "passed": False, "reason": "no evidence to verify against"}
        else:
            window = float(plan["verification"]["window_seconds"])
            config = twin_config.apply_overrides(ev["config"], {
                "api.ready_pods": state["replicas"], "workload.duration_s": window + 30.0, "workload.warmup_s": 30.0,
                "workload.segments": [{"start_s": 0, "rate_rps": float(demand["value"])}]})
            fault = state["fault"]
            interventions = [{"at_s": 0, "kind": fault["kind"], "factor": fault["factor"]}] if fault else []
            seed = int(row["digest"][-8:], 16) % 1_000_000
            m = simulate(config, seed=seed, interventions=interventions)["metrics"]
            baseline = simulate(twin_config.apply_overrides(config, {"api.ready_pods": plan["from"]}), seed=seed)["metrics"]
            if fault and fault.get("concurrent_deployment"):
                # synthetic fault: someone else deploys to the target while the change is being verified
                db.execute("UPDATE sim_targets SET resource_version = resource_version + 1, generation = generation + 1, last_change_id = ? "
                           "WHERE tenant_id = ? AND target_uid = ?", ("external-deployment", tenant, plan["target_uid"]))
            passed = bool(m["latency_ms"]["p95"] is not None and m["latency_ms"]["p95"] <= plan["verification"]["p95_limit_ms"]
                          and m["failed_request_fraction"] == 0 and m["confirmation_slo_met"])
            verification = {"status": "passed" if passed else "regressed", "passed": passed, "window_seconds": window,
                            "p95_ms": m["latency_ms"]["p95"], "p95_limit_ms": plan["verification"]["p95_limit_ms"],
                            "failed_request_fraction": m["failed_request_fraction"], "max_confirmation_queue_age_s": m["max_confirmation_queue_age_s"],
                            "baseline_p95_ms_before_change": baseline["latency_ms"]["p95"], "demand_rps": demand["value"], "demand_point_at": demand["ts"],
                            "replicas": state["replicas"], "seed": seed, "injected_fault": fault,
                            "data_label": "synthetic simulation output (not a measurement)"}
        db.execute("UPDATE proposals SET verification = ? WHERE tenant_id = ? AND proposal_id = ?",
                   (json.dumps(verification, sort_keys=True), tenant, row["proposal_id"]))
        if verification["passed"]:
            _transition(db, row, "succeeded", actor, now, {"verification": verification})
        elif verification["status"] == "unknown":
            _transition(db, row, "halted", actor, now, {"reason": "verification impossible: evidence missing", "runbook": RUNBOOK})
        else:
            _transition(db, row, "compensating", actor, now, {"verification": verification})
            self._compensate(row, actor, now)

    def _compensate(self, row: dict, actor: str, now: str, resumed: bool = False) -> None:
        """A rollback is another governed action: current state, policy and the kill switch are checked again."""
        db, tenant, plan, pid = self.db, row["tenant_id"], row["plan"], row["proposal_id"]
        state = target_state(db, tenant, plan["target_uid"])
        record = db.one("SELECT status FROM executions WHERE tenant_id = ? AND proposal_id = ? AND step = 'compensate'", (tenant, pid))
        if state and state["last_change_id"] == f"{pid}:compensate" and state["replicas"] == plan["compensation"]["to"]:
            if record is None:
                db.insert("executions", {"tenant_id": tenant, "proposal_id": pid, "step": "compensate", "idempotency_key": f"{pid}:compensate",
                                         "status": "dispatched", "at": now})
            self._applied(row, "compensate", state, actor, now)       # already rolled back before the interruption: do not repeat
            _transition(db, row, "compensated", actor, now, {"after": state, "reconciled": True, "restored_replicas": state["replicas"]})
            return
        if state is None or state["last_change_id"] != f"{pid}:apply":
            _transition(db, row, "halted", actor, now, {"reason": "rollback conflicts with a later change to the target; not reverted",
                                                        "state": state, "runbook": RUNBOOK})
            return
        row["applied_version"] = state["resource_version"]
        result, _ = _decide(db, self.engine, row, now, "compensate")
        if result["decision"] != "allow":
            _transition(db, row, "halted", actor, now, {"reason": "rollback not authorized", "reasons": result["reasons"],
                                                        "failed_closed": result["failed_closed"], "runbook": RUNBOOK})
            return
        if record is None:
            db.insert("executions", {"tenant_id": tenant, "proposal_id": pid, "step": "compensate", "idempotency_key": f"{pid}:compensate",
                                     "status": "dispatched", "before_state": json.dumps(state, sort_keys=True), "at": now})
        try:
            after = self.executor.set_replicas(tenant, plan["target_uid"], to=plan["compensation"]["to"], expected_version=state["resource_version"],
                                               change_id=f"{pid}:compensate", now=now)
        except Refused as exc:
            _transition(db, row, "halted", actor, now, {"reason": f"rollback refused by the executor ({exc.code})", "runbook": RUNBOOK})
            return
        except Exception as exc:   # noqa: BLE001 — interrupted rollback: stays 'compensating' until resumed and reconciled; never loops
            db.insert("proposal_transitions", {"tenant_id": tenant, "proposal_id": pid, "from_state": "compensating", "to_state": "compensating",
                                               "actor": actor, "at": now,
                                               "detail": json.dumps({"interrupted": f"no acknowledgement ({type(exc).__name__})",
                                                                     "next": "resume reconciles actual state first"})})
            return
        self._applied(row, "compensate", after, actor, now)
        _transition(db, row, "compensated", actor, now, {"after": after, "restored_replicas": after["replicas"]})

    # -- reading -----------------------------------------------------------------------------
    def get(self, who: Principal, proposal_id: str) -> dict:
        row = _load(self.db, who.tenant_id, proposal_id)
        last = self.db.one("SELECT detail FROM proposal_transitions WHERE tenant_id = ? AND proposal_id = ? ORDER BY seq DESC LIMIT 1",
                           (who.tenant_id, proposal_id))
        detail = json.loads(last["detail"]) if last else {}
        first = self.db.one("SELECT detail FROM proposal_transitions WHERE tenant_id = ? AND proposal_id = ? ORDER BY seq LIMIT 1", (who.tenant_id, proposal_id))
        return {"model_basis": (json.loads(first["detail"]) if first else {}).get("model_basis"), "proposal_id": proposal_id, "state": row["state"], "terminal": row["state"] in TERMINAL, "plan": row["plan"],
                "digest": row["digest"], "created_by": row["created_by"], "actor_kind": row["actor_kind"], "created_at": row["created_at"],
                "reasons": detail.get("reasons", []), "verification": row["verification"], "decision_id": proposal_id,
                "automatic_dispatch": False, "executor": "simulated (isolated synthetic state only)"}

    def list(self, who: Principal, limit: int = 50) -> list[dict]:
        rows = self.db.query("SELECT proposal_id, state, created_by, created_at, plan FROM proposals WHERE tenant_id = ? "
                             "ORDER BY created_at DESC, proposal_id LIMIT ?", (who.tenant_id, min(max(limit, 1), 200)))
        return [{"proposal_id": r["proposal_id"], "state": r["state"], "created_by": r["created_by"], "created_at": r["created_at"],
                 "from": json.loads(r["plan"])["from"], "to": json.loads(r["plan"])["to"], "mode": json.loads(r["plan"])["mode"]} for r in rows]

    def decision(self, who: Principal, decision_id: str) -> dict:
        """Everything needed to audit or reproduce a decision: plan, policy results, approvals, execution, verification."""
        db, tenant = self.db, who.tenant_id
        row = _load(db, tenant, decision_id)
        plan = row["plan"]

        def rows(table: str, order: str) -> list[dict]:
            out = db.query(f"SELECT * FROM {table} WHERE tenant_id = ? AND proposal_id = ? ORDER BY {order}", (tenant, decision_id))
            for r in out:
                r.pop("tenant_id", None)
                for key in ("detail", "reasons", "before_state", "after_state"):
                    if isinstance(r.get(key), str):
                        r[key] = json.loads(r[key])
            return out

        try:
            exp = experiments.get(db, tenant, plan["experiment_id"], include_series=False)
            experiment = {"experiment_id": exp["experiment_id"], "kind": exp["kind"], "status": exp["status"],
                          "result_digest": (exp["manifest"] or {}).get("result_digest"), "config_digest": (exp["manifest"] or {}).get("config_digest"),
                          "replay": f"aci simulate --replay {exp['experiment_id']}"}
            snapshot = core.get_snapshot(db, tenant, plan["snapshot_id"])
        except core.NotFound:
            experiment, snapshot = None, None
        denials = [t for t in rows("proposal_transitions", "seq") if t["to_state"] in ("denied", "halted", "expired", "failed")]
        return {"decision_id": decision_id, "proposal_id": decision_id, "state": row["state"], "plan": plan, "digest": row["digest"],
                "digest_valid": _digest(plan) == row["digest"], "created_by": row["created_by"], "actor_kind": row["actor_kind"],
                "timeline": rows("proposal_transitions", "seq"), "policy_decisions": rows("policy_decisions", "seq"),
                "approvals": rows("approvals", "at, approver"), "executions": rows("executions", "at, step"),
                "verification": row["verification"], "snapshot": snapshot, "experiment": experiment,
                "why_denied": [r for t in denials for r in t["detail"].get("reasons", [])] or
                              [{"code": "halted", "detail": t["detail"].get("reason")} for t in denials if t["detail"].get("reason")],
                "fresh_approval_required_if": ["the plan changes in any field (new digest)", "the target's version changes",
                                               "the policy version changes", "the proposal expires", "the tenant, actor or target differs"],
                "reproduce": {"observation": f"GET /v1/resources/{plan['target_uid']}?valid_at=<snapshot.as_of>&known_at=<snapshot.known_at>",
                              "simulation": experiment and experiment["replay"], "policy": "policy_decisions[].input_digest identifies each evaluated input",
                              "note": "Simulation and verification are deterministic given the stored seeds and configuration."}}
