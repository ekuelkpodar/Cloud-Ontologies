# Resume notes

- Branch: `claude/awesome-planck-usnett` (never `main`, no PR unless asked).
- Milestones M0–M8 are implemented; honest status per item is in `docs/implementation-status.md`, gaps in `docs/limitations.md`.
- Last passing commands (2026-12-20): `.venv/bin/python -m pytest tests` → 334 passed, 3 skipped (PostgreSQL lane);
  `pytest -m postgres` with `ACI_TEST_POSTGRES_URL=$(scripts/pg-local.sh start)` → 3 passed; `make ci`; `make demo` (14 checks);
  `cd apps/web && npm run e2e` → 4 passed. Details: `docs/test-results.md`.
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

1. Apply recorded identity merge decisions in `GraphView`.
2. Run scenario/experiment/governance tests on PostgreSQL (only the store contract lane runs there today).
3. Reduce the 140 `mypy` errors and add type checking to `make ci`.
4. Install the Network Dynamics Engine in an isolated environment (licence permitting) and run the two cross-checks against it.
5. Build an independent labelled corpus for inventory and dependency precision/recall.
6. Web client: surface forecast evaluation and CQ14–17; auto-refresh the experiment list.
7. First hosted run of `.github/workflows/ci.yml`; build `deploy/compose.yaml` somewhere with a container runtime.
8. Serve Swagger UI assets locally so `/v1/docs` works offline.

Outstanding failures: none in the test suites. `mypy` fails (not gated).
