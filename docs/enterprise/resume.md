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
- Next: W03 remainder (routes name permissions; worker and CLI paths), then W01 (live-transport interfaces), W02 (durable ingestion log).
- Failing tests: none.
