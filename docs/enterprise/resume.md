# Enterprise extension — continuation notes

Read `CLAUDE.md`, then `docs/enterprise/status.md` (newest entry first) and the row of the workstream you
continue in `docs/enterprise/requirements-matrix.md`. The plan and its milestone order are in
`docs/enterprise/implementation-plan.md`.

## Commands

    make setup && make validate && make demo      # offline baseline
    make ci                                        # lint, types, tests, generated-file drift
    U=$(scripts/pg-local.sh start | tail -1); ACI_TEST_POSTGRES_URL=$U .venv/bin/python -m pytest tests -m postgres; scripts/pg-local.sh stop
    cd apps/web && npx tsc --noEmit && npm run build && npm run e2e

## State

- Done: M0 (baseline, plan, matrix); M1/W03 first slice (OIDC verifier, permission model, start-up refusals).
- Done too: M1/W01 first slice (opt-in live read-only adapters, mock-tested).
- Done too: M1/W02 first slice (durable ingestion log in the store, ADR 0010, two API routes).
- Done too: M2/W05 first slice (`graph/sparse.py`, `POST /v1/graph/analytics`, measured 10k/100k/1M tiers).
- Done too: M2/W04 first slice (`twin/calibrate.py`, model registry, three routes; generated ground truth only).
- Done too: M3/W07 first slice (`graph/spectral.py`, six more queries on the analytics route).
- Done too: M3/W06 first slice (`graph/anomaly.py`, scored on held-out generated cases).
- Done too: W06 second slice (stored findings, suppression, triage, routes under `/v1/findings/structural`).
- Done too: M4/W08 first slice (`twin/cascade.py`, `POST /v1/cascades/simulations`).
- Done too: M4/W09 first slice (`twin/optimize.py`, `POST /v1/plans/resources`).
- Done too: M5/W11 first slice (`security/posture.py`, routes under `/v1/posture`).
- Done too: M5/W10 first slice (`governance/runbooks.py`, `/v1/runbooks`, `/v1/incidents`).
- Done too: M6 first slices — W12 (`integrations/decisions.py`, `integrations/outbound.py`, `security/imports.py`) and W13 (`governance/execution.py`, mock client only, not connected).
- Done too: M7 first slices — W14 (`scripts/enterprise_benchmarks.py`, `benchmarks/report.md`) and W15 (`tests/e2e/test_enterprise_hardening.py`, `readiness.md`).
- Done too: the end-to-end walk (`make enterprise-scenario`, `tests/e2e/test_enterprise_scenario.py`): 9 steps done, 6 partly.
- Done too: web views "Security posture" and "Incidents & drift" with `apps/web/e2e/enterprise.test.cjs`; `/v1/me` lists permissions.
- Done too: `docs/enterprise/final-report.md` (checkpoint report with the requirements table; lists what is not done against the definition of done).
- Done too: `ontology-crosswalk.md` with its test (no term minted); CLI `aci posture|drift|runbooks|incident|cascade` (read-only).
- Done too: vocabulary release 0.2.0 with the six terms, shapes, examples and three queries (run on examples only).
- Done too: stored findings, exceptions, incidents, models and proposals are projected as RDF and validated (`graph/rdf_records.py`).
- Done too: per-route permission table (`api/access.py`; an undeclared route answers 503), secret scan in `make ci`,
  kept posture evaluations (migration 0013), failure domains query, CloudEvents wrapper for ingestion.
- Done too: hash chain over the governance audit trail (migration 0014, `GET /v1/governance/audit/integrity`, shown on the governance page).
- Done too: incident replay on generated cases (`governance/incident_eval.py`), Wilson intervals on counted proportions and an
  in-process ingestion rate in the benchmark roll-up (82 results; every target still NOT EVALUATED).
- Done too: structural engine `structural-2` (slowly built concentration, judged against supplied history) with its own held-out seeds.
  The web scan sends up to eight earlier recorded times; the route is tested end to end on ingested inventory.
- Done too: audit checkpoint, `secret_scan.py --history`, what else reaches an unhealthy dependency in incident advice,
  kept resource plans (migration 0015) and kept failure scenarios (migration 0016; latest migration); weekly `advisories.yml`; Vite 6.4.6.
- Next, in this order: posture answers are now stored when kept (migration 0013) but not yet projected to RDF; plans and failure scenarios can be kept but are not projected to RDF; (web views and controls cover every route family; a supplied cascade model can be run from the page but not kept from it); then the per-row remainders. Earlier note, now done: the final requirements table (§9) in `docs/enterprise/final-report.md`; then remaining web views (cascade lab, planning studio, calibration, spectral, readiness/benchmarks, triage controls and an incident form) and the open remainders per row in `requirements-matrix.md`. Earlier note, now done: web views for the new routes (§4: structural findings triage, posture, incidents and runbooks, readiness/benchmarks) in `apps/web`, with browser tests; then the final requirements table (§9); then the open remainders per row in `requirements-matrix.md`. Earlier note, now done: the end-to-end synthetic scenario (brief §8) as one test that walks discovery → findings → posture → incident → plan → proposal (simulated) → audit; then web views for the new routes (§4: findings triage, posture, incidents, benchmarks/readiness) and the final requirements table (§9). After that, the open remainders listed per row in `requirements-matrix.md`. Earlier note, now done: M7 — W14 (one command that reruns every benchmark and writes a roll-up with NOT EVALUATED for unmeasured targets) and W15 (failure-mode and security tests: restart, tenant isolation sweep over all new routes, input limits), then the end-to-end synthetic scenario (brief §8), web views (§4) and the final requirements table (§9). Earlier note, now done: M6 — W12 ecosystem integration (export/import formats, webhooks out disabled by default) and W13 governed execution adapters (interfaces and dry-run only; production disabled), then M7 (W14 benchmark harness roll-up, W15 reliability and security validation), the end-to-end synthetic scenario (brief §8), web views (§4) and the final requirements table (§9). Earlier note, now done: W10 runbook catalog and incident-to-proposal flow (typed runbooks with risk class, prerequisites, verification, rollback; hypotheses from alerts + structural findings + posture; simulation only; high-risk actions are escalations). Then M6 (W12, W13), M7 (W14, W15), the end-to-end scenario and web views. Earlier note, now done: W11 posture rules (pass / fail / unknown / not applicable / stale, exceptions with expiry, no certification claims), then W10 runbook catalog and incident-to-proposal flow. Earlier note, now done: W09 multi-resource, multi-objective planner (typed decision variables, hard constraints never relaxed, Pareto frontier, abstention; evaluate candidates with `twin/cascade.py` and the calibrated twin gate), then M5. Rest of M4 — W08 cascading failure simulation on sparse snapshots, W09 multi-objective optimization. W03 remainder (all routes name permissions) is still open.
- Failing tests: none.
