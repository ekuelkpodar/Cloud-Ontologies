# Resume notes

- Branch: `claude/awesome-planck-usnett` (never `main`, no PR unless asked).
- Milestones M0–M8 are implemented; honest status per item is in `docs/implementation-status.md`, gaps in `docs/limitations.md`.
- Last passing commands (2026-12-22): `.venv/bin/python -m pytest tests` → 423 passed, 49 skipped (PostgreSQL lane);
  `pytest -m postgres` with `ACI_TEST_POSTGRES_URL=$(scripts/pg-local.sh start)` → 49 passed; `make ci` (now includes mypy);
  `make demo` (14 checks); `scripts/compose-smoke.sh [postgres|tests|neo4j]` (needs a Docker daemon: start `dockerd` by hand here,
  and set `ACI_BUILD_CA_BUNDLE=/root/.ccr/ca-bundle.crt` behind this workspace's proxy); `cd apps/web && npm run e2e` → 14 passed. Details: `docs/test-results.md`.
- Fresh checkout: `make setup && make test && make demo`; optional `make opa`, `make setup-web`.
- After editing: ontology → `.venv/bin/ucio codegen`; fixtures → `scripts/build_fixtures.py`; anything the generated docs show
  (mappings, questions, integrations) → `make docs`. `make ci` fails on drift.
- Pitfalls: in mapping packs YAML reads an unquoted `null:` key as None (the mapper handles both);
   no `from __future__ import annotations` in modules that define FastAPI routes using the injected `Who`;
  `pyproject` sets `-q`, so add `-rs` or drop a `-q` to see the pytest summary; the demo fixture in `tests/conftest.py`
  is a `FixtureLoader` (use `.db`).
- Map: `aci.graph.view.GraphView(db, tenant, valid_at, known_at)` answers point-in-time questions;
  `aci.twin.scenario.create/resolve`, `aci.twin.experiments.Runner`, `aci.twin.plans`; `aci.governance.service.Governance`;
  `aci.api.questions.QUESTIONS`; `aci.integrations.matrix`.

## Next useful work, in order

1. An independent labelled corpus. The scorer is ready (`aci score-labels`, `docs/labelled-corpus.md`); the labels must
   come from someone other than the fixture author. Until then the recall and precision targets are unmeasured.
2. OCI: a real response is the only way left to confirm `additionalDetails` keys and type-name casing
   (`oci search resource structured-search --query-text "query instance resources return allAdditionalFields"`, run by
   an authorized reader on a tenancy they own; this repository must not do it).
3. Owner decision: should the API be allowed to call a policy engine that is not on loopback (the compose OPA service)?
   Today `OpaPolicy` refuses any non-loopback URL (ADR 0005), so compose runs OPA unused.

4. Work down the table "Requirements of the brief found unmet by a re-audit" at the end of `docs/limitations.md`
   (none of it needs approval; verify each item before fixing it).

Outstanding failures: none.
