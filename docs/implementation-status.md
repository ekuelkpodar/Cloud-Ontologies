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
| M1 | Ontology, shapes, mappings, fixture graph, vocabulary docs | in progress | `make validate` |
| M2 | Event history, bitemporal, provider packs, projection | planned | |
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
