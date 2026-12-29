"""Capability matrix: what each optional integration does today, with an honest status label.

Statuses: tested locally · fixture-tested · implemented but unverified · blocked · planned.
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _opa() -> str | None:
    local = ROOT / ".tools" / "opa"
    return str(local) if local.exists() else shutil.which("opa")


def matrix() -> list[dict]:
    opa = _opa()
    return [
        {"integration": "Local policy engine", "capability": "replica-change decisions, fail closed", "status": "tested locally",
         "live_contact": False, "evidence": "tests/integration/test_governance.py"},
        {"integration": "Open Policy Agent", "capability": "same decisions from policies/replica_change.rego over loopback HTTP",
         "status": "tested locally", "live_contact": False, "available_here": bool(opa),
         "evidence": "tests/integration/test_opa.py against the pinned binary from `make opa`; without it the tests are skipped "
                     "and reported as skipped"},
        {"integration": "AEGIS-T2A", "capability": "build decision request, interpret ALLOW / AWAIT_APPROVAL / DENY; never dispatches",
         "status": "implemented but unverified", "live_contact": False,
         "evidence": "tests/contract/test_integrations.py (shape only); scripts/aegis-crosscheck.sh evaluated the sibling's own gateway policy "
                     "offline with the pinned OPA and fed its ALLOW / AWAIT_APPROVAL / DENY answers to the adapter (2026-12-22). "
                     "The request the adapter builds was not checked against anything, and no AEGIS service was run",
         "blocker": "installed revision decides once per intent and cannot bind a decision to a plan digest and state version"},
        {"integration": "Network Dynamics Engine", "capability": "export_snapshot, validate_capabilities, run_experiment (M/M/1, Erlang-B), import_results",
         "status": "tested locally", "live_contact": False,
         "evidence": "scripts/unde-crosscheck.sh against unde 0.1.0 in a throwaway environment (analytic helpers and StaticGraph.from_edges, "
                     "2026-12-20); tests/contract/test_integrations.py runs without the engine and then uses the labelled local reference",
         "blocker": "upstream has no licence, so it is neither vendored nor a dependency; the cross-check is opt-in, not part of the default suite"},
        {"integration": "Autonomous-Cyber-Defense", "capability": "export cloud-ontology-resources 0.1 envelope (opaque references only)",
         "status": "tested locally", "live_contact": False,
         "evidence": "scripts/defense-crosscheck.sh: the sibling's own reader (the function behind its validate-only endpoint) accepted "
                     "both demo tenants' exports whole and refused a wrong tenant and extra fields (2026-12-22, opt-in, throwaway "
                     "environment); tests/contract/test_integrations.py runs without the sibling",
         "blocker": "the contract is still a proposal in the sibling repository; its HTTP endpoint was not run and nothing was exchanged"},
        {"integration": "Equation discovery (USDE, Complexity Atlas)",
         "capability": "export_bundle (de-identified experiment bundle), submit_equation, review_equation (reviewer other than the submitter)",
         "status": "implemented but unverified", "live_contact": False,
         "evidence": "tests/contract/test_discovery.py; neither tool is present, so the bundle format has no counterpart to be checked against"},
        {"integration": "Sector extension",
         "capability": "versioned package (ucio-sector-0.1.0): a Sector class and three links, shapes, the event contracts by digest, and "
                       "one synthetic freight example. No real sector's requirements are encoded",
         "status": "fixture-tested", "live_contact": False,
         "evidence": "tests/semantic/test_sector.py; packages/contracts/sector-package.json"},
        {"integration": "PostgreSQL store", "capability": "event/assertion store with the same migrations as SQLite",
         "status": "tested locally", "live_contact": False,
         "evidence": "ACI_TEST_POSTGRES_URL=$(scripts/pg-local.sh start) pytest -m postgres (local throwaway server: store, governance, scenario and "
                     "identity-merge suites, the HTTP walkthrough and the command line)"},
        {"integration": "Neo4j projection", "capability": "rebuildable graph projection via outbox", "status": "tested locally", "live_contact": False,
         "evidence": "scripts/compose-smoke.sh neo4j against Neo4j 5.26 in a throwaway container (row-for-row comparison, replay, damage and "
                     "rebuild, no cross-tenant relationship); tests/integration/test_remote_projection.py covers the consumer without Neo4j",
         "blocker": "opt-in: filled from the command line against a loopback address; the API never reads from it"},
        {"integration": "Compose profile", "capability": "API, OPA and optional PostgreSQL containers; API published on loopback only", "status": "tested locally",
         "live_contact": False,
         "evidence": "scripts/compose-smoke.sh, SQLite and PostgreSQL modes (health, refused anonymous read, inventory, CQ1, OPA reachable); "
                     "run locally and as the CI `compose` job; the API does not call the OPA container"},
        {"integration": "Kubernetes lab (kind)", "capability": "namespaced lab manifests and a default-deny network policy", "status": "implemented but unverified",
         "live_contact": False, "evidence": "deploy/lab/ (never applied)", "blocker": "lab modes are refused by the service; no cluster is authorized"},
        {"integration": "Live provider collection (AWS Config, Kubernetes, Azure, GCP, OCI)", "capability": "read-only collectors behind explicit opt-in profiles",
         "status": "fixture-tested", "live_contact": False, "evidence": "tests/integration (recorded pagination, throttling, access-denied fixtures)",
         "blocker": "no credentials are assumed; live reads were never attempted"},
        {"integration": "Plan-bound external decision (AEGIS-T2A)", "capability": "verify that a decision names this tenant, plan digest, state version, step and "
         "scope, is unexpired, unreplayed and carries a valid integrity tag; a bound ALLOW still dispatches nothing", "status": "fixture-tested", "live_contact": False,
         "evidence": "tests/contract/test_enterprise_integrations.py", "blocker": "the inspected sibling issues intent-level answers only; no counterpart produces this contract"},
        {"integration": "External findings import", "capability": "external-findings/1 envelope: deduplicated, kept with origin, own-tenant resources only, no payload fields",
         "status": "fixture-tested", "live_contact": False, "evidence": "tests/contract/test_enterprise_integrations.py",
         "blocker": "the contract is this platform's own and was not agreed with any counterpart"},
        {"integration": "Lab execution adapter (Deployment replicas)", "capability": "typed operation registry, admission conditions, dry run, one patch under the expected "
         "version, reconciliation after a lost answer, compensation that never overwrites another actor", "status": "implemented but unverified", "live_contact": False,
         "evidence": "tests/unit/test_execution_plane.py (mock client only)", "blocker": "not connected to the service; no cluster or lab is authorized and no client is constructed"},
        {"integration": "External language model", "capability": "none — explanations are deterministic templates over typed capabilities",
         "status": "planned", "live_contact": False, "evidence": "packages/aci/agent", "blocker": "infrastructure data is never sent to an external model by default"},
    ]


def as_markdown() -> str:
    rows = ["| Integration | Capability | Status | Evidence | Blocker |", "|---|---|---|---|---|"]
    rows += [f"| {r['integration']} | {r['capability']} | **{r['status']}** | {r['evidence']} | {r.get('blocker') or ''} |" for r in matrix()]
    return "\n".join(rows)
