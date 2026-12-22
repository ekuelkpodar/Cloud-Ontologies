"""Exchange with external equation-discovery tools (the brief names USDE and Complexity Atlas).

No such tool is present in this environment and neither defines a contract this code could be checked against, so the
bundle format is this system's own and the integration is labelled *implemented but unverified*. Two things are done:

* `export_bundle` turns one finished experiment into a de-identified bundle: hypothesis, model assumptions,
  interventions, seeds, results and residuals. No tenant, identifier, name or free text from the graph is included.
* An equation a tool proposes for a bundle is recorded as *proposed* and stays so until a reviewer other than the
  submitter accepts or rejects it. The expression is text. It is never evaluated, and no model here reads it.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from ucio.identity import opaque_id

from ..api import service
from ..store.db import Database
from ..twin import experiments

BUNDLE_VERSION = "experiment-bundle-1"
CONFIG_SECTIONS = ("api", "cache", "database", "workers", "confirmation_queue", "retries", "workload", "slo", "control", "calibration")
CONFIG_SCALARS = ("service_time_distribution", "arrival_process", "service_time_cv", "model_version")
RESULT_KEYS = ("capacity_seconds", "p50_ms", "p95_ms", "p99_ms", "failed_request_fraction", "time_outside_slo_s",
               "max_confirmation_queue_age_s", "time_to_recover_s", "scale_events", "accept_slo_met", "confirmation_slo_met")
EXPRESSION = re.compile(r"^[A-Za-z0-9_ .,+\-*/^()=<>\[\]]{1,500}$")
NAME = re.compile(r"^[A-Za-z0-9_.\- ]{1,80}$")


class Refused(ValueError):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def _plain(value: Any) -> Any:
    """Numbers, booleans and short code-like strings only: anything else is dropped rather than risk carrying a name."""
    if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        return value if re.fullmatch(r"[a-z0-9][a-z0-9_.\-]{0,40}", value) else None
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items() if re.fullmatch(r"[a-z0-9_]{1,40}", str(k))}
    return None


def _digest(doc: dict) -> str:
    return "sha256:" + hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def export_bundle(db: Database, tenant: str, experiment_id: str) -> dict:
    job = experiments.get(db, tenant, experiment_id, include_series=False)
    if job["status"] != "succeeded" or not job["result"] or not job["manifest"]:
        raise Refused(409, "only a finished experiment can be exported")
    config, result, kind = job["manifest"]["config"], job["result"], job["kind"]
    assumptions = {s: _plain(config.get(s)) for s in CONFIG_SECTIONS if s in config} | {k: _plain(config.get(k)) for k in CONFIG_SCALARS if k in config}
    interventions = [{k: _plain(v) for k, v in item.items() if k in ("kind", "at_s", "value", "factor")} for item in job["manifest"]["interventions"]]
    if kind == "benchmark":
        hypothesis = {"statement": "Under this workload at least one controller meets both objectives in every seed, and the cheapest such "
                                   "controller can be named.", "outcome": _plain(result.get("cheapest_feasible")),
                      "supported": result.get("cheapest_feasible") is not None}
        seeds = list(result["seeds"])
        results = {arm: [{"seed": r["seed"]} | {k: r.get(k) for k in RESULT_KEYS} for r in rows] for arm, rows in result["runs"].items()}
        residuals = {arm: [{"seed": r["seed"]} | _plain(r["prediction_residuals"]) for r in rows if "prediction_residuals" in r]
                     for arm, rows in result["runs"].items() if any("prediction_residuals" in r for r in rows)}
    elif kind == "run":
        controller = _plain(job["request"].get("controller", "fixed"))
        summary = result.get("summary") or {}
        hypothesis = {"statement": f"The '{controller}' controller meets both objectives under this workload.",
                      "outcome": {"accept_slo_met": summary.get("accept_slo_met"), "confirmation_slo_met": summary.get("confirmation_slo_met")},
                      "supported": bool(summary.get("accept_slo_met") and summary.get("confirmation_slo_met"))}
        seeds = [job["request"].get("seed")]
        results = {controller: [{"seed": seeds[0]} | {k: summary.get(k) for k in RESULT_KEYS}]}
        res = (result.get("controller") or {}).get("prediction_residuals")
        residuals = {controller: [{"seed": seeds[0]} | _plain(res)]} if res else {}
    else:
        raise Refused(422, f"experiments of kind '{kind}' are not exported: a plan comparison has no residuals to offer")
    body = {"bundle_version": BUNDLE_VERSION, "kind": kind, "origin": "synthetic", "hypothesis": hypothesis,
            "model": {"name": "discrete-event twin", "assumptions": assumptions,
                      "limitations": [text for text in (result.get("limitations") or result.get("notes") or []) if isinstance(text, str)]},
            "interventions": interventions, "seeds": seeds, "results": results, "residuals": residuals,
            "units": {"capacity_seconds": "pod-seconds", "p50_ms": "ms", "p95_ms": "ms", "p99_ms": "ms", "failed_request_fraction": "fraction",
                      "time_outside_slo_s": "s", "max_confirmation_queue_age_s": "s", "time_to_recover_s": "s", "residuals": "requests/s"},
            "residuals_note": "Residuals are prediction errors of the forecasting controllers only. Arms that predict nothing have none.",
            "review": "An equation derived from this bundle is a proposal. It is recorded as proposed and has no effect until a reviewer "
                      "other than its submitter accepts it; acceptance is a record, and no model reads it."}
    return {"bundle": body, "bundle_digest": _digest(body), "experiment_id": experiment_id,
            "de_identified": True, "excluded": ["tenant", "scenario and snapshot identifiers and names", "resource identifiers and names",
                                                 "who ran the experiment and when", "time series"]}


def submit_equation(db: Database, tenant: str, actor: str, now: str, *, experiment_id: str, bundle_digest: str, target: str, expression: str,
                    tool: str, claimed_fit: dict | None = None) -> dict:
    if not EXPRESSION.fullmatch(expression) or not NAME.fullmatch(target) or not NAME.fullmatch(tool):
        raise Refused(422, "target, tool and expression must be short plain text; an expression may use letters, digits and arithmetic signs only")
    try:
        current = export_bundle(db, tenant, experiment_id)
    except service.NotFound as exc:
        raise Refused(404, "experiment not found") from exc
    if current["bundle_digest"] != bundle_digest:
        raise Refused(409, "the bundle digest does not match this experiment's bundle: the equation was derived from something else")
    proposal_id = opaque_id("eq", tenant, experiment_id, target, expression, tool)
    if db.one("SELECT 1 AS x FROM equation_proposals WHERE tenant_id = ? AND proposal_id = ?", (tenant, proposal_id)) is None:
        db.insert("equation_proposals", {"proposal_id": proposal_id, "tenant_id": tenant, "experiment_id": experiment_id, "bundle_digest": bundle_digest,
                                         "target": target, "expression": expression, "tool": tool, "status": "proposed",
                                         "claimed_fit": json.dumps(_plain(claimed_fit or {}), sort_keys=True), "submitted_by": actor, "submitted_at": now})
    return get_equation(db, tenant, proposal_id)


def _row(row: dict) -> dict:
    out = dict(row)
    out.pop("tenant_id", None)
    out["claimed_fit"] = json.loads(out["claimed_fit"]) if out.get("claimed_fit") else {}
    out["claimed_fit_verified"] = False
    out["in_use"] = False
    out["note"] = ("Recorded only. The expression is never evaluated and no model in this system reads an accepted equation."
                   if out["status"] == "accepted" else "Not accepted: it must not be relied on.")
    return out


def get_equation(db: Database, tenant: str, proposal_id: str) -> dict:
    row = db.one("SELECT * FROM equation_proposals WHERE tenant_id = ? AND proposal_id = ?", (tenant, proposal_id))
    if row is None:
        raise Refused(404, "equation proposal not found")
    return _row(row)


def list_equations(db: Database, tenant: str) -> list[dict]:
    return [_row(r) for r in db.query("SELECT * FROM equation_proposals WHERE tenant_id = ? ORDER BY submitted_at, proposal_id", (tenant,))]


def review_equation(db: Database, tenant: str, reviewer: str, now: str, proposal_id: str, *, decision: str, rationale: str) -> dict:
    current = get_equation(db, tenant, proposal_id)
    if decision not in ("accept", "reject"):
        raise Refused(422, "decision must be accept or reject")
    if len(rationale.strip()) < 10:
        raise Refused(422, "a review needs a rationale of at least ten characters")
    if current["status"] != "proposed":
        raise Refused(409, f"this proposal was already {current['status']}; a review is final")
    if reviewer == current["submitted_by"]:
        raise Refused(403, "the submitter of an equation cannot review it")
    db.execute("UPDATE equation_proposals SET status = ?, reviewed_by = ?, reviewed_at = ?, rationale = ? "
               "WHERE tenant_id = ? AND proposal_id = ? AND status = 'proposed'",
               ("accepted" if decision == "accept" else "rejected", reviewer, now, rationale.strip()[:1000], tenant, proposal_id))
    return get_equation(db, tenant, proposal_id)
