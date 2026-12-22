# Runbook — back up and restore the store

**What has to be kept.** Only the store: it owns the history (events, statements, snapshots, experiments, proposals,
audit rows). The graph read model, RDF exports and a Neo4j projection are rebuilt from it and need no backup.

## SQLite (the default)

1. Back up — safe while the API is running:
   `aci backup --data-dir .demo --out /secure/place/ucio-2026-12-22.sqlite`
   The command uses SQLite's online backup, refuses to overwrite a file, writes the copy with mode 0600 and prints the
   event count, the result of `PRAGMA integrity_check` and a SHA-256. Keep the SHA-256 with the file.
2. Restore — into a **new** directory, never over a running store:
   `mkdir restored && cp /secure/place/ucio-2026-12-22.sqlite restored/ucio.sqlite`
3. Verify: `aci projection-rebuild --data-dir restored --json` must report `identical: true` and
   `consistent_with_store: true`. Then ask a question you know the answer to (`aci query cq 1 --data-dir restored`).
4. Point the API at it: `aci serve --data-dir restored`.

Tested: `tests/integration/test_offboard.py::test_backup_restores_to_the_same_answers` (same answer before and after).

## PostgreSQL

`aci backup` refuses a server database on purpose. Use `pg_dump --format=custom` and `pg_restore` into an **empty**
database, then run `aci projection-rebuild --database-url …` as above. This path is **implemented but unverified**:
no dump and restore of the PostgreSQL store has been run in this repository.

## What a backup contains

Everything every tenant ever sent that passed redaction, so treat the file like the store itself: it is not
encrypted, and the API's tenant checks do not apply to someone holding the file. Jobs that were running when the
backup was taken are stored as running; when the API starts on the restored store it marks them `failed` with the
error "interrupted" (`tests/integration/test_scenarios.py`), and they can be submitted again.

In this repository the store holds synthetic data only.
