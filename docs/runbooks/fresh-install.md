# Runbook — fresh install and walkthrough

1. `git clone` the repository and check out the working branch.
2. `make setup` — creates `.venv` from `requirements.lock`. Needs network access to a Python package index once.
3. `make validate` — expect the codegen check and semantic tests to pass.
4. `make test` — fast lane. `make test-all` adds the slow simulations (several minutes).
5. `make demo` — expect `Demonstration complete: all checks passed.` and 14 `[ok]` lines. Output is also in
   `.demo/demo-transcript.txt`; compare with `docs/demo-transcript.md` (ids differ per run, figures do not).
6. Optional: `make opa` downloads a pinned, checksum-verified OPA binary into `.tools/`; without it the three OPA
   tests are skipped and reported as skipped.
7. Optional: `make setup-web && make serve`, then open `http://127.0.0.1:8765`.
8. Optional PostgreSQL lane: `ACI_TEST_POSTGRES_URL=$(scripts/pg-local.sh start) .venv/bin/python -m pytest -m postgres`
   then `scripts/pg-local.sh stop`. Uses a throwaway local server under `/tmp`.
9. `make clean-demo` removes `.demo/` (only if it carries the `.aci-demo` marker).

If a step fails: `make lint`, then rerun the failing test with `-x -q`. Fixture drift is fixed by
`.venv/bin/python scripts/build_fixtures.py`; ontology drift by `.venv/bin/ucio codegen`.
