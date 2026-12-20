# ADR 0001 — Turtle is the authoritative vocabulary; everything else is generated

**Status:** accepted (M1)

**Context.** The ontology must be usable without the application, and several artifacts (JSON-LD context, JSON
Schemas, relationship registry, vocabulary dictionary) describe the same terms.

**Decision.** Files under `ontology/` are edited by hand. `ucio codegen` generates `ontology/contexts/*.jsonld`,
`packages/contracts/*` and `docs/ontology/vocabulary.md`. `ucio codegen --check` fails on drift and runs in `make validate` and CI.

**Consequences.** One place to change a term. Generated files are committed so consumers need no toolchain. A
contributor who forgets codegen gets a failing check, not silent divergence.
