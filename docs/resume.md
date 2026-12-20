# Resume notes

- Branch: `claude/awesome-planck-usnett` (never `main`, no PR unless asked).
- Milestones M0–M8 are implemented; honest status per item is in `docs/implementation-status.md`, gaps in `docs/limitations.md`.
- Last passing commands (2026-12-20): `.venv/bin/python -m pytest tests` → 345 passed, 45 skipped (PostgreSQL lane);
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

1. An independent labelled corpus for inventory and dependency precision/recall. Labels must come from someone other
   than the fixture author; nothing in the repository can serve as its own truth set.
2. Owner decision: the three `not-in-docs` kinds (`AWS::ElastiCache::CacheCluster`, Azure blob containers, Azure site
   functions) are confirmed absent from the documented sources. Replace them with kinds those sources emit, or map
   them from a different API (ElastiCache `DescribeCacheClusters`, ARM list calls).
3. Attribute paths inside `configuration`, `properties`, `additionalDetails`; Kubernetes ObjectMeta page; OCI returned
   casing (needs real `oci search resource-type list` output from an authorized reader).
   Old AWS examples show upper-case type names (`AWS::EC2::VOLUME`); decide whether the AWS pack should fold case.
4. Build `deploy/compose.yaml` somewhere with a container runtime.
5. Job progress: `Runner` stores only a state; record done/total (the benchmark already reports it) and show it.
6. Lookup by alias (ADR 0008) if wanted.

Outstanding failures: none.
