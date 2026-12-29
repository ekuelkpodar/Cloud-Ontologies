"""The enterprise end-to-end walk on the synthetic freight-booking estate (enterprise brief §8).

    .venv/bin/python scripts/enterprise_scenario.py [--out DIR]

Everything runs in this process against the offline demo fixtures. Nothing outside the process is contacted, every
value is synthetic, and the only execution is the simulated executor. Each step is reported as done, partly done
(with what is missing) or not done. The original demo (`make demo`) is untouched.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
QUIET = {"workload.duration_s": 120, "workload.warmup_s": 20, "workload.segments": [{"start_s": 0, "rate_rps": 50}]}
BASELINE = "2026-01-01T09:00:00Z"


def walk() -> dict:
    from fastapi.testclient import TestClient

    from aci.api.app import create_app
    from aci.twin import calibrate
    from aci.twin.config import apply_overrides, reference_config
    from tests.conftest import Ids, auth
    api, ids = TestClient(create_app(load_demo=True)), Ids()
    analyst, operator, approver, rival = (auth(f"demo-{n}") for n in ("freight-analyst", "freight-operator", "freight-approver", "rival-operator"))
    steps: list[dict] = []

    def step(number: int, title: str, status: str, facts: dict, missing: str | None = None):
        steps.append({"step": number, "title": title, "status": status, "facts": facts} | ({"missing": missing} if missing else {}))

    def ok(response, expected=(200, 201, 202)):
        assert response.status_code in expected, (response.request.url.path, response.status_code, response.text[:300])
        return response.json()

    def wait(experiment_id: str) -> dict:
        deadline = time.time() + 180
        while time.time() < deadline:
            job = ok(api.get(f"/v1/experiments/{experiment_id}", params={"series": False}, headers=analyst))
            if job["status"] not in ("queued", "running"):
                return job
            time.sleep(0.1)
        raise AssertionError("experiment did not finish")

    counts_before = ok(api.get("/v1/quality", headers=analyst))["counts"]
    rival_before = ok(api.get("/v1/resources", headers=rival))["total"]

    inventory, health = ok(api.get("/v1/resources", headers=analyst)), ok(api.get("/v1/ingest/health", headers=operator))
    step(1, "Replay the fixture inventory and event stream", "done", {"resources": inventory["total"], "data": "synthetic fixtures", "ingest_health_keys": sorted(health)[:6]})

    summary_now = ok(api.post("/v1/graph/analytics", json={"query": "summary"}, headers=analyst))
    summary_then = ok(api.post("/v1/graph/analytics", json={"query": "summary", "valid_at": BASELINE}, headers=analyst))
    snapshot = ok(api.post("/v1/snapshots", json={"name": "enterprise-walk"}, headers=analyst))
    step(2, "Validate the representation and establish historical graph snapshots", "done",
         {"nodes_now": summary_now["node_count"], "nodes_at_baseline": summary_then["node_count"], "snapshot_now": summary_now["snapshot"], "snapshot_at_baseline": summary_then["snapshot"],
          "validation": "SHACL validation of the fixtures runs in `make validate`, not in this walk"})

    scenario = ok(api.post("/v1/scenarios", json={"name": "enterprise-walk", "snapshot_id": snapshot["snapshot_id"]}, headers=analyst))
    step(3, "Synthetic demand variation and benign deployment changes", "partly",
         {"scenario": scenario["scenario_id"], "demand": "the scenario's synthetic workload, with a quiet 50 rps variant used below"},
         missing="benign deployment changes are not injected in this walk; they are covered on generated estates by scripts/eval_structural_anomalies.py")

    scan = ok(api.post("/v1/findings/structural/scans", json={"baseline_valid_at": BASELINE}, headers=operator))
    detectors = sorted({f["detector"] for f in scan["findings"]})
    step(4, "A missing or reconfigured dependency and a constrained database", "partly", {"recorded_change_used": "the fixtures' own changes between 09:00 and now", "detectors_fired": detectors},
         missing="no dependency is removed in this walk, because scenarios never write observed state; removal is exercised on generated estates and in the cascade step")
    expected = ok(api.post("/v1/findings/structural/scans", json={"baseline_valid_at": BASELINE, "store": False, "expected_nodes": [scan["findings"][0]["subject"]]}, headers=operator))
    step(5, "Detect structural drift and say why a change is or is not an anomaly", "done",
         {"findings": len(scan["findings"]), "example": {k: scan["findings"][0][k] for k in ("detector", "severity", "explanation") if k in scan["findings"][0]},
          "after_declaring_the_change_expected": len(expected["findings"]), "authorizes_change": any(f["authorizes_change"] for f in scan["findings"]),
          "baseline_sufficient": scan["baseline_sufficient"]})

    spectrum = api.post("/v1/graph/analytics", json={"query": "spectrum", "layers": ["service"]}, headers=analyst)
    step(6, "Spectral and topological changes with uncertainty", "partly" if spectrum.status_code == 200 else "not done",
         ({k: spectrum.json()[k] for k in ("method", "exact", "direction", "approximation") if k in spectrum.json()} if spectrum.status_code == 200 else {"status_code": spectrum.status_code}),
         missing="one spectrum of the current service layer; no before/after comparison in this walk and no persistent homology anywhere")

    dataset = calibrate.generate_observations(apply_overrides(reference_config(), {"api.cpu_ms": 38, "database.write_ms": 55, "cache.hit_rate": 0.7, "cache.hit_ms": 4.5, "cache.miss_read_ms": 28, "service_time_cv": 0.8}), seed=2)
    model = ok(api.post("/v1/twin/calibrations", json={"dataset": dataset}, headers=operator))
    gate = ok(api.get(f"/v1/twin/models/{model['model_id']}", params={"arrival_rate_rps": 50, "api_pods": 4}, headers=analyst))["gate"]
    step(7, "Calibrate the twin on synthetic training data and evaluate on held-out synthetic regimes", "done",
         {"model": model["model_id"], "state": model["state"], "data_origin": model["data_origin"], "heldout_passed": model["heldout"]["passed"],
          "high_risk_recommendations_allowed": gate["high_risk_recommendations_allowed"], "why": gate["reasons"]})

    cascade = ok(api.post("/v1/cascades/simulations", json={"scenario": {"shocks": [{"node": ids.orders}], "horizon_s": 600}, "criticality": True}, headers=analyst))
    impacted = cascade["result"]["detail"]["impacted"]
    step(8, "Simulate a dependency cascade", "done", {"shock": "the orders database stops", "impacted": len(impacted), "booking_service_impacted": ids.booking in impacted,
                                                      "conditional_on_scenario": cascade["result"]["conditional_on_scenario"], "executes_nothing": cascade["executes_nothing"]},
         missing="recovery times and service objectives come from the derived model's defaults, not from measurements")

    problem = {"schema": "plan-problem/1", "currency": "USD",
               "variables": [{"id": "api.replicas", "type": "replicas", "current": 6, "min": 2, "max": 14, "step": 1, "unit_cost": 0.10, "max_step": 4},
                             {"id": "db.tier", "type": "db_capacity", "current": "m", "requires_approval": True,
                              "options": {"m": {"cost": 0.50, "capacity": 300, "connections": 200}, "l": {"cost": 1.20, "capacity": 600, "connections": 500}}}],
               "stages": [{"id": "api", "capacity": [{"variable": "api.replicas", "coef": 50}], "service_time_s": 0.02, "max_utilization": 0.8, "unit": "api.replicas", "survive_one_loss": True},
                          {"id": "db", "capacity": [{"variable": "db.tier", "attribute": "capacity"}], "demand_share": 0.5, "service_time_s": 0.01, "max_utilization": 0.8}],
               "demand": {"rate": 300, "scenarios": [{"name": "nominal", "factor": 1.0}, {"name": "+20%", "factor": 1.2}]},
               "constraints": [{"id": "db-connections", "class": "coupling", "op": "<=", "bound": 0, "reason": "each replica holds 40 connections",
                                "terms": [{"variable": "api.replicas", "coef": 40}, {"variable": "db.tier", "attribute": "connections", "coef": -1}]}]}
    plan = ok(api.post("/v1/plans/resources", json={"problem": problem}, headers=analyst))
    step(9, "Multi-resource optimization against the no-op and feasible alternatives", "done",
         {"status": plan["status"], "recommended": (plan.get("recommended") or {}).get("assignment"), "cheapest_feasible": (plan.get("cheapest_feasible") or {}).get("assignment"),
          "hard_constraints_relaxed": plan["hard_constraints_relaxed"], "creates_proposal": plan["creates_proposal"], "problem": "hand-written, not derived from the estate"})

    posture = ok(api.post("/v1/posture/evaluations", json={}, headers=operator))
    incident = ok(api.post("/v1/incidents", json={"service_id": ids.booking, "started_at": "2026-01-01T10:30:00Z", "symptoms": ["latency", "saturation"],
                                                  "baseline_valid_at": BASELINE}, headers=operator))
    step(10, "Evaluate posture rules and correlate findings with incident evidence", "done",
         {"posture": posture["summary"]["totals"], "note": posture["summary"]["note"], "hypotheses": [(h["kind"], h["share"]) for h in incident["correlation"]["hypotheses"]]})
    recommended = incident["outcome"] == "recommend"
    step(11, "A bounded recommendation from the runbook catalog", "done" if recommended else "partly",
         {"outcome": incident["outcome"], "runbook": incident["runbook_id"], "reason": incident["recommendation"]["reason"], "executes_nothing": incident["executes_nothing"]},
         missing=None if recommended else "the fixtures record no replica shortfall, so the stated symptom alone leads to an abstention; a recommendation from recorded "
                                          "evidence is shown in tests/unit/test_runbooks.py; the proposal in step 12 is made by the operator, not from this incident")

    job = api.post("/v1/experiments", json={"scenario_id": scenario["scenario_id"], "controller": "fixed", "seed": 1, "overrides": QUIET | {"api.ready_pods": 5}}, headers=analyst)
    evidence = wait(ok(job)["experiment_id"])
    body = {"scenario_id": scenario["scenario_id"], "experiment_id": evidence["experiment_id"], "to": 5}
    advice = ok(api.post("/v1/proposals", json=body, headers=operator))
    ok(api.put("/v1/governance", json={"mode": "simulated"}, headers=operator))
    denied = ok(api.post("/v1/proposals", json=body, headers={**operator, "Idempotency-Key": "walk-denied"}))
    self_approval = api.post(f"/v1/proposals/{denied['proposal_id']}/review", json={"decision": "approve", "digest": denied["digest"]}, headers=operator).status_code
    ok(api.post(f"/v1/proposals/{denied['proposal_id']}/review", json={"decision": "approve", "digest": denied["digest"]}, headers=approver))
    ok(api.post(f"/v1/simulated-environment/{denied['plan']['target_uid']}/inject", json={"redeploy": True}, headers=operator))      # the simulated target changes under the plan
    refused = ok(api.post(f"/v1/proposals/{denied['proposal_id']}/execute", headers={**operator, "Idempotency-Key": "walk-x1"}))
    approved = ok(api.post("/v1/proposals", json=body, headers={**operator, "Idempotency-Key": "walk-approved"}))
    ok(api.post(f"/v1/proposals/{approved['proposal_id']}/review", json={"decision": "approve", "digest": approved["digest"]}, headers=approver))
    done = ok(api.post(f"/v1/proposals/{approved['proposal_id']}/execute", headers={**operator, "Idempotency-Key": "walk-x2"}))
    step(12, "A denied proposal and a correctly approved simulated one", "done",
         {"default_mode_gives_advice_only": advice["reasons"][0]["code"], "proposer_approving_own_change": self_approval, "denied_state": refused["state"],
          "denied_because": [r.get("code") for r in (refused.get("reasons") or [])], "approved_state": done["state"]})

    replay = ok(api.post(f"/v1/proposals/{approved['proposal_id']}/execute", headers={**operator, "Idempotency-Key": "walk-x2"}))
    governance = ok(api.get("/v1/governance", headers=analyst))
    step(13, "Verify the simulated action; halt under a conflict", "partly",
         {"verification_passed": done["verification"]["passed"], "replay_repeats_nothing": replay.get("idempotent_replay"), "executor_calls": governance["executor_calls"],
          "conflict": "the plan whose target changed was refused before dispatch"},
         missing="compensation after a failed verification is exercised in tests/integration/test_governance.py, not in this walk")

    decision = ok(api.get(f"/v1/decisions/{approved['proposal_id']}", headers=analyst))
    counts_after = ok(api.get("/v1/quality", headers=analyst))["counts"]
    step(14, "Decision lineage; no change to observed infrastructure; no tenant leakage", "done",
         {"timeline": [t["to_state"] for t in decision["timeline"]], "experiment_digest": decision["experiment"]["result_digest"], "observed_state_unchanged": counts_after == counts_before,
          "rival_sees_decision": api.get(f"/v1/decisions/{approved['proposal_id']}", headers=rival).status_code, "rival_sees_incident": api.get(f"/v1/incidents/{incident['incident_id']}", headers=rival).status_code,
          "rival_inventory_unchanged": ok(api.get("/v1/resources", headers=rival))["total"] == rival_before, "production_execution": governance["production_execution"]})

    audit = ok(api.get("/v1/governance/audit", headers=operator))
    step(15, "Export reports and an audit record", "partly", {"audit_entries": len(audit["items"]), "audit_actions": sorted({entry["action"] for entry in audit["items"]}), "this_report": "written by this script"},
         missing="benchmark results come from `make enterprise-benchmarks`; the evidence bundle from `make export`")
    by_status = {s: sum(x["status"] == s for x in steps) for s in ("done", "partly", "not done")}
    return {"scenario": "enterprise end-to-end walk", "data_label": "synthetic", "contacted": "nothing outside this process", "execution": "simulated executor only", "steps": steps,
            "summary": by_status}


def markdown(report: dict) -> str:
    lines = ["# Enterprise end-to-end walk", "", f"Data: **{report['data_label']}**. Contacted: {report['contacted']}. Execution: {report['execution']}.", "",
             f"Steps: {report['summary']['done']} done, {report['summary']['partly']} partly, {report['summary']['not done']} not done.", "",
             "| # | Step | Status | What is missing |", "|---|---|---|---|"]
    lines += [f"| {s['step']} | {s['title']} | {s['status']} | {s.get('missing', '')} |" for s in report["steps"]]
    lines += ["", "## Facts per step", ""]
    for s in report["steps"]:
        lines += [f"### {s['step']}. {s['title']}", "", "```json", json.dumps(s["facts"], indent=1, sort_keys=True, default=str), "```", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / ".demo" / "enterprise-scenario")
    args = parser.parse_args()
    report = walk()
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True, default=str) + "\n")
    (args.out / "report.md").write_text(markdown(report))
    for s in report["steps"]:
        print(f"{s['step']:>2}. [{s['status']:^8}] {s['title']}")
    print(f"report: {args.out / 'report.md'}")


if __name__ == "__main__":
    main()
