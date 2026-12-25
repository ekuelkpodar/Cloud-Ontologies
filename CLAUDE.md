# Cloud-Ontologies — working notes for Claude Code sessions

Read `docs/resume.md` first, then `docs/implementation-status.md`. The full specification is
`docs/implementation-brief.md` (M0–M8).

## Commands
- `make setup` — venv + pinned deps (`requirements.lock`). `make setup-web` — build the web client.
- `make test` (fast lane) · `make test-all` · `make validate` · `make lint` · `make e2e`
- `make demo` — deterministic offline walkthrough · `make benchmark` · `make export` · `make clean-demo`
- `.venv/bin/ucio codegen` after ANY change under `ontology/` (CI fails on drift).
- `make docs` after ANY change to an API route, request model or the ingestion envelope (regenerates
  `packages/contracts/openapi.json`, the JSON Schemas and `apps/web/src/api/generated.ts`; CI fails on drift).

## Invariants (do not break)
- Turtle under `ontology/` is authoritative. `ontology/contexts/*.jsonld`, `packages/contracts/*`,
  `docs/ontology/vocabulary.md` are generated.
- Nothing joins across tenants. Display names, addresses and tags are never keys.
- The event/assertion store owns history; RDF/graph views are rebuildable projections.
- Scenarios never write observed state. Default mode is `advise`; only `simulated` execution exists.
- No real cloud, cluster or tenant is ever contacted. No secrets, customer data or generated DBs in git.
- Policy failures fail closed. Never replace a policy test with an always-allow stub.
- Label every feature honestly: tested locally / fixture-tested / implemented but unverified / blocked / planned.
- Work only on branch `claude/awesome-planck-usnett`; never push to `main`, never open a PR unless asked.
- Sibling repos under `/home/user/ekuelkpodar/` are read-only references.
