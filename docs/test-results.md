# Test results

Recorded on 2026-12-20 in the build workspace (Linux, Python 3.13.18, Node 22, Chromium via Playwright). Commands were
run as written; nothing below is inferred.

| Command | Result |
|---|---|
| `.venv/bin/python -m pytest tests` (`make test-all`) | **670 passed, 49 skipped** (2026-12-22). The 49 skips are the PostgreSQL lane (`ACI_TEST_POSTGRES_URL` not set). The three OPA tests ran against a real OPA 1.4.2 binary on loopback. |
| `ACI_TEST_POSTGRES_URL=$(scripts/pg-local.sh start) .venv/bin/python -m pytest tests -m postgres` | **49 passed** (local throwaway PostgreSQL 16): store contract, governance, scenario and identity-merge suites, the HTTP operations walkthrough and the command line (full demonstration included) |
| `.venv/bin/python -m mypy` | `Success: no issues found in 68 source files` (now part of `make ci`) |
| `make ci` (ruff, mypy, codegen check, ontology validation, fast lane, generated-docs check) | passed |
| `make demo` | all 14 self-checks passed in ≈70 s (`docs/demo-transcript.md`) |
| `make benchmark` | report written, 5 matched seeds, 42 s (`experiments/benchmarks/report.md`) |
| `make export`, `make projection-rebuild` | bundle written; projection digests identical and consistent with the store |
| `scripts/compose-smoke.sh neo4j` (needs Docker) | 10 of 10 checks against Neo4j 5.26 in a throwaway container (2026-12-22): 467 rows equal to the believed assertions, replay harmless, damage detected, rebuild restores, no cross-tenant relationship, only documented properties sent |
| `cd apps/web && npx tsc --noEmit && npm run build && npm run e2e` | type check clean; build succeeded; **17 passed, 0 failed** browser tests (walkthrough, operations, conflict decision and ontology browser at 1280 px and 390 px; further views; capabilities; the merged-record notice; keyboard-only use) |
| `UNDE_SRC=<checkout> scripts/unde-crosscheck.sh` | passed against `unde` 0.1.0 in a throwaway environment: M/M/1 and Erlang-B agree with the local reference to 1e-16; `StaticGraph.from_edges` accepts the export. Opt-in, not in the default suite. |
| GitHub Actions workflow `ci` on commit `8c8e6b2` | all three jobs (fast, slow, web) succeeded on hosted runners. The two earlier runs failed: a generated doc depended on the optional OPA binary, and the web tests assumed a global Playwright. |
| `npm audit` (web dev tooling) | 0 advisories on 2026-12-30 after moving Vite from 5.4.21 to 6.4.6 (before: 2, in the Vite/esbuild development server; none in runtime dependencies) |

Not run: the kind manifests under `deploy/` (no cluster authorized; the compose files were run, see the rows above), any live provider read, any exchange
with a sibling service.

Without the optional OPA binary (`make opa`) the three OPA tests are skipped and reported as skipped.
