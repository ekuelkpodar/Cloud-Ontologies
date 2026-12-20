# Implementation status ledger

Branch: `claude/awesome-planck-usnett` · Updated at each milestone · Spec: `docs/implementation-brief.md`

Status vocabulary: **tested locally** (executed here) · **fixture-tested** (executed against recorded
synthetic fixtures only) · **implemented, unverified** · **blocked** · **planned**.

## Environment baseline (M0)

| Item | Finding |
|---|---|
| Repository at start | `README.md` only (one line); no tests, manifests or CI → baseline: 0 tests, 0 failures |
| Toolchain | Python 3.13.18, uv, Node 22.23.5 / npm 10.9.9, Chromium + Playwright preinstalled, PostgreSQL 16 binaries, Java |
| Docker | client installed, **no daemon** → Compose profile cannot be executed here |
| Network | package registries and public GitHub reads allowed; demo runtime is offline |
| Credentials | none used, none required |
| Sibling repos | inspected read-only at pinned commits, see `docs/integrations/inspection-2026-12-20.md` |

## Milestones

| ID | Scope | Status | Evidence (command → result) |
|---|---|---|---|
| M0 | Baseline, skeleton, harness | tested locally | `make test` |
| M1 | Ontology, shapes, mappings, fixture graph, vocabulary docs | tested locally | `make validate`, `tests/semantic` |
| M2 | Event history, bitemporal, provider packs, projection | fixture-tested | `pytest tests` → 197 passed, 3 skipped (SQLite); 200 passed with `ACI_TEST_POSTGRES_URL` (local PostgreSQL 16) |
| M3 | API, CLI, interactive graph | planned | |
| M4 | Twin and simulation | planned | |
| M5 | Forecasts and optimization | planned | |
| M6 | Governance boundary, simulated execution | planned | |
| M7 | Optional integrations | planned | |
| M8 | Release hardening | planned | |

## Requirement ledger

| Req | Milestone | Implementation | Test | Outcome | Remaining |
|---|---|---|---|---|---|
| §5.1 identity tuple, opaque IDs, tenant separation | M0 | `packages/ucio/identity.py` | `tests/unit/test_identity.py` | tested locally (9) | alias/merge events → M2 |
| §5.1 namespaces, versionIRI, deprecations, migration | M1 | `ontology/core/ucio-core.ttl`, `packages/ucio/vocab.py` | `tests/semantic/test_vocabulary.py` | tested locally | |
| §5.2 30 domain modules, depth marked | M1 | `ontology/modules/*.ttl`, `ontology/examples/*.ttl` | `tests/semantic/test_vocabulary.py` | tested locally (20 core / 10 extension) | |
| §5.3 relationship registry | M1 | `ontology/core/ucio-core.ttl`, `packages/contracts/registry.json` | `tests/semantic/test_vocabulary.py` | tested locally | |
| §5.4 executable example | M1 | `ontology/examples/freight-booking.ttl` | `tests/semantic/test_queries.py` | tested locally | |
| §5.5 bounded entailment, derivations, retraction | M1 | `packages/ucio/reasoning.py` | `tests/semantic/test_reasoning.py` | tested locally, cross-checked with `owlrl` | |
| §5.5 SHACL, validate→infer→validate, repair hints | M1 | `ontology/shapes/ucio-shapes.ttl`, `packages/ucio/validation.py` | `tests/semantic/test_shapes.py` | tested locally (29 negative cases, reason asserted) | |
| §5.5 external alignments | M1 | `ontology/mappings/alignments.ttl` | parse test | provisional mappings (offline) | verify versions online → `docs/sources.md` |
| §6.2 envelope, redaction, quarantine, idempotency | M2 | `packages/aci/ingestion/{envelope,redaction,pipeline}.py` | `tests/integration/test_ingestion.py` | fixture-tested | |
| §6.2 bitemporal history, late correction, deletion | M2 | `packages/aci/store/history.py` | `tests/integration/test_bitemporal.py` (golden replay, half-open bounds, hypothesis invariants) | tested locally | |
| §6.1 collection contract (pagination, throttling, access denied, partial, resume) | M2 | `packages/aci/connectors/collect.py` | `test_ingestion.py` | fixture-tested (recorded transport only) | live transports: not implemented; none verified |
| §6.1 provider packs AWS / Azure / Google Cloud / OCI, 6 families each | M2 | `ontology/mappings/*.yaml`, `packages/aci/connectors/mapping.py` | `test_ingestion.py` | fixture-tested; native type strings **provisional** (recalled, not re-verified online) | verify against provider docs → `docs/sources.md` |
| §6.2 Kubernetes mapper (UID identity, owner refs, Secrets refused) | M2 | `packages/aci/connectors/kubernetes.py` | `test_ingestion.py` | fixture-tested; no cluster contacted | |
| §6.2 traces → window-scoped `calls`, candidate rule | M2 | `connectors/otel.py`, `graph/inference.py` | `test_ingestion.py` | fixture-tested | |
| Terraform desired state, FOCUS-shaped billing, metrics store | M2 | `connectors/{terraform,billing}.py`, `store/metrics.py` | `test_ingestion.py` | fixture-tested | cost allocation rules → M5 |
| Tenant isolation (same names + native ids in two tenants) | M2 | pipeline, `graph/view.py` | `test_ingestion.py::test_same_names_and_native_ids_in_two_tenants_never_join` | tested locally | API-level isolation → M3 |
| Projection: outbox, checkpoint, lag, rebuild, verify | M2 | `packages/aci/graph/projection.py` | `test_ingestion.py::test_projection_lags_catches_up_and_rebuilds_identically` | tested locally | Neo4j/Cypher export → M7 |
| RDF slice conforms to shapes (validate → infer → validate) | M2 | `packages/aci/graph/rdf.py` | `test_ingestion.py::test_rdf_slice_of_each_tenant_conforms_and_answers_sparql` | tested locally | |
| Dependency evaluation (hard/soft/fallback/ANY group/condition scope) | M2 | `packages/aci/graph/view.py` | `test_ingestion.py::test_dependency_semantics_hard_soft_fallback_and_groups` | tested locally | fallback capacity check → M4 twin |
| PostgreSQL profile | M2 | `packages/aci/store/db.py`, `scripts/pg-local.sh` | `tests/integration/test_postgres.py` | tested locally against local PostgreSQL 16 (skipped unless `ACI_TEST_POSTGRES_URL` is set) | Compose profile blocked: no Docker daemon here |

## Known gaps after M2
- Identity alias/merge decisions are recorded (`record_identity_decision`) but views do not yet apply merges.
- `make demo|e2e|benchmark|export|serve` reference CLI commands that arrive in M3–M6.
- No live connector exists; nothing in this repository can contact a provider or cluster.

