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
- Next: W06 remainder (store findings: dedup, suppression with expiry, triage, feedback; `POST /v1/findings/structural/scan` and list/triage routes), then M4 — W08 cascading failure simulation on sparse snapshots, W09 multi-objective optimization. W03 remainder (all routes name permissions) is still open.
- Failing tests: none.
