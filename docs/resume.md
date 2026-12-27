# Resume notes

- Branch: `claude/awesome-planck-usnett` (never `main`, no PR unless asked).
- Milestones M0–M8 are implemented; honest status per item is in `docs/implementation-status.md`, gaps in `docs/limitations.md`.
- Last passing commands (2026-12-22): `.venv/bin/python -m pytest tests` → 447 passed, 49 skipped (PostgreSQL lane);
  `pytest -m postgres` with `ACI_TEST_POSTGRES_URL=$(scripts/pg-local.sh start)` → 49 passed; `make ci` (now includes mypy);
  `make demo` (14 checks); `scripts/compose-smoke.sh [postgres|tests|neo4j]` (needs a Docker daemon: start `dockerd` by hand here,
  and set `ACI_BUILD_CA_BUNDLE=/root/.ccr/ca-bundle.crt` behind this workspace's proxy); `cd apps/web && npm run e2e` → 15 passed. Details: `docs/test-results.md`.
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
3. Decided by the owner on 2026-12-22: the policy engine stays loopback-only (ADR 0005). Do not add a non-loopback
   policy host; in compose the OPA container stays unused by the API.

4. Both re-audit tables in `docs/limitations.md` are worked through (second one on 2026-12-22). Still open there and
   needing no approval: finer response schemas. All 57 operations declare a success schema and every test response is
   checked against it; list rows and what the web client reads are described, but benchmark results and the per-question
   answers stay typed only as object or array (no API test fetches a finished benchmark).
   The web client's views still import the hand-written types; `apps/web/src/api/contractCheck.ts` compares them
   with the generated ones and should get a line for each type a view starts to read.
5. Owner decision: the repository declares Apache-2.0 but has no `LICENSE` file.

Outstanding failures: none.
