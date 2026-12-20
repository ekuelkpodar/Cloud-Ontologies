# Test results

Recorded on 2026-12-20 in the build workspace (Linux, Python 3.13.18, Node 22, Chromium via Playwright). Commands were
run as written; nothing below is inferred.

| Command | Result |
|---|---|
| `.venv/bin/python -m pytest tests` (`make test-all`) | **334 passed, 3 skipped** in 193 s. The 3 skips are the PostgreSQL lane (`ACI_TEST_POSTGRES_URL` not set). The three OPA tests ran against a real OPA 1.4.2 binary on loopback. |
| `ACI_TEST_POSTGRES_URL=$(scripts/pg-local.sh start) .venv/bin/python -m pytest tests -m postgres` | **3 passed** (local throwaway PostgreSQL 16) |
| `make ci` (ruff, codegen check, ontology validation, fast lane, generated-docs check) | passed |
| `make demo` | all 14 self-checks passed in ≈70 s (`docs/demo-transcript.md`) |
| `make benchmark` | report written, 5 matched seeds, 42 s (`experiments/benchmarks/report.md`) |
| `make export`, `make projection-rebuild` | bundle written; projection digests identical and consistent with the store |
| `cd apps/web && npx tsc --noEmit && npm run build && npm run e2e` | type check clean; build succeeded; **4 passed, 0 failed** browser tests (walkthrough and operations flows at 1280 px and 390 px) |
| `.venv/bin/python -m mypy` | **fails: 140 errors in 25 files** (not gated) |
| `npm audit` (web dev tooling) | 2 advisories in the Vite/esbuild development server; none in runtime dependencies |

Not run: anything under `deploy/` (no container runtime; no cluster authorized), any live provider read, any exchange
with a sibling service.

Without the optional OPA binary (`make opa`) the three OPA tests are skipped and reported as skipped.
