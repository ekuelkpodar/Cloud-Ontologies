# Resume notes

- Branch: `claude/awesome-planck-usnett` (never `main`, no PR unless asked).
- Milestones M0–M8 are implemented; honest status per item is in `docs/implementation-status.md`, gaps in `docs/limitations.md`.
- Last passing commands (2026-12-20): `.venv/bin/python -m pytest tests` → 354 passed, 45 skipped (PostgreSQL lane);
  `pytest -m postgres` with `ACI_TEST_POSTGRES_URL=$(scripts/pg-local.sh start)` → 45 passed; `make ci` (now includes mypy);
  `make demo` (14 checks); `cd apps/web && npm run e2e` → 6 passed. Details: `docs/test-results.md`.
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
2. OCI: keys inside `additionalDetails` and the casing of returned type names need real output from an authorized
   reader (`oci search resource structured-search` with a `return allAdditionalFields` clause), or the per-resource
   API pages. Azure: the Resource Graph shape of subscriptions (`properties.state`).
3. Kubernetes: read the ObjectMeta, Pod, HPA, Service and EndpointSlice reference tables (pages are ~400k characters;
   fetch by offset past the navigation) and confirm the fields `connectors/kubernetes.py` reads.
4. Compose: run the `postgres` profile; decide whether the API should call the OPA container (the client is
   loopback-only by design, ADR 0005) and put the compose run into CI.
5. Google Cloud project state: accept both `lifecycleState` (v1) and `state` (v3).

Outstanding failures: none.
