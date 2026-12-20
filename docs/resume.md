# Resume notes

- Branch: `claude/awesome-planck-usnett`
- Current milestone: **M2** (event store, bitemporal history, provider packs, projection)
- Last passing command: `.venv/bin/python -m pytest tests` → 163 passed
- Setup on a fresh checkout: `make setup` then `make test`
- Next concrete change: `packages/aci/store/` (SQLite migrations, events, assertions, outbox),
  then `packages/aci/ingestion/pipeline.py` and the golden late-correction replay test.
- Outstanding failures: none.
