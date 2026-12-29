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
- Next: W02 (durable ingestion log with consumer offsets, inbox deduplication, dead-letter quarantine), then W03 remainder (routes name permissions) and M2.
- Failing tests: none.
