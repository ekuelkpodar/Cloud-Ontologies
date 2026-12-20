# Resume notes

- Branch: `claude/awesome-planck-usnett`
- Milestones done: M0, M1, M2 (see `docs/implementation-status.md`). Current: **M3** (API, CLI, interactive graph).
- Last passing command: `.venv/bin/python -m pytest tests` → 197 passed, 3 skipped
  (200 passed with `ACI_TEST_POSTGRES_URL=$(scripts/pg-local.sh start)`; stop with `scripts/pg-local.sh stop`).
- Setup on a fresh checkout: `make setup` then `make test`.
- Fixtures: edit `scripts/build_fixtures.py`, run it, commit the result (a test fails on drift).
  Ontology: edit Turtle, run `.venv/bin/ucio codegen`.
- How the pieces fit: `aci.ingestion.loader.FixtureLoader(open_database()).run()` replays
  `fixtures/manifest.json` with an injected clock; `aci.graph.view.GraphView(db, tenant, valid_at, known_at)`
  answers point-in-time questions; `aci.graph.rdf.to_rdf(view)` gives the SHACL-checked RDF slice.
- Next concrete change: `packages/aci/api/app.py` (FastAPI, brief §12 endpoints, tenant from the
  authenticated context), `packages/aci/cli/main.py` (ingest, query, diff, explain, export, demo, serve,
  projection-rebuild), then the web client under `apps/web` and Playwright tests.
- Planned design for M4–M6 (decided, not built): heap-based discrete-event simulator, 25 rps/pod,
  database limit 80 connections with 8 reserved and pool 8/pod → at most 9 API pools (8 once worker
  pools are counted), four controllers (fixed, reactive, forecast, MPC), local policy + OPA client
  that fails closed, simulated executor only.
- Outstanding failures: none.
