# Resume notes

- Branch: `claude/awesome-planck-usnett` (never `main`, no PR unless asked).
- Milestones M0–M8 are implemented; honest status per item is in `docs/implementation-status.md`, gaps in `docs/limitations.md`.
- Last passing commands (2026-12-20): `.venv/bin/python -m pytest tests` → 340 passed, 43 skipped (PostgreSQL lane);
  `pytest -m postgres` with `ACI_TEST_POSTGRES_URL=$(scripts/pg-local.sh start)` → 43 passed; `make ci` (now includes mypy);
  `make demo` (14 checks); `cd apps/web && npm run e2e` → 6 passed. Details: `docs/test-results.md`.
- Fresh checkout: `make setup && make test && make demo`; optional `make opa`, `make setup-web`.
- After editing: ontology → `.venv/bin/ucio codegen`; fixtures → `scripts/build_fixtures.py`; anything the generated docs show
  (mappings, questions, integrations) → `make docs`. `make ci` fails on drift.
- Pitfalls: no `from __future__ import annotations` in modules that define FastAPI routes using the injected `Who`;
  `pyproject` sets `-q`, so add `-rs` or drop a `-q` to see the pytest summary; the demo fixture in `tests/conftest.py`
  is a `FixtureLoader` (use `.db`).
- Map: `aci.graph.view.GraphView(db, tenant, valid_at, known_at)` answers point-in-time questions;
  `aci.twin.scenario.create/resolve`, `aci.twin.experiments.Runner`, `aci.twin.plans`; `aci.governance.service.Governance`;
  `aci.api.questions.QUESTIONS`; `aci.integrations.matrix`.

## Next useful work, in order

1. An independent labelled corpus for inventory and dependency precision/recall. Labels must come from someone other
   than the fixture author; nothing in the repository can serve as its own truth set.
2. First hosted run of `.github/workflows/ci.yml`; build `deploy/compose.yaml` somewhere with a container runtime.
3. Apply identity merges in the RDF slice and stored projection too (today: point-in-time view and resource detail only);
   decide what alias decisions should do.
4. Run the API, CLI and experiment-runner tests on PostgreSQL.
5. Make CQ15 a job with progress like `POST /v1/plans/compare`; put the time scope of CQ14/CQ17 in `time_scope`.
6. Browser coverage for the remaining questions, resume and the agent identity.
7. Re-verify provider type strings against live documentation (`docs/sources.md`).

Outstanding failures: none.
