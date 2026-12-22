# Runbook — remove a tenant

Removing a tenant deletes its history. It is the only operation in this system that deletes history, it exists only
on the local command line (`aci offboard`), and no API route or agent capability can reach it.

1. **Decide and record** who asked, and what must be kept for them. Nothing in the store records this for you.
2. **Export** what must be kept: `aci export --tenant <tenant> --out <dir>` (reproducibility bundle) and, if wanted,
   the RDF slice and the resource list. Check the bundle opens.
3. **Back the whole store up** (see `backup-restore.md`). After step 5 this is the only way back.
4. **Look first:** `aci offboard --tenant <tenant> --json` prints the number of rows per table and deletes nothing.
5. **Delete:** `aci offboard --tenant <tenant> --confirm <tenant> --json`. The confirmation must repeat the tenant id
   exactly. All 26 tenant tables are cleared in one transaction; the result must show `remaining_total: 0` and
   `projection_consistent: true`.
6. **Remove the tenant's access.** This release has no identity provider: the only identities are the built-in demo
   ones in `packages/aci/api/auth.py`, which keep working against the now empty tenant. A deployment with a real
   identity provider removes the tenant there, and removes its entry in the policy file (`policies/demo-policy.yaml`).
7. **Derived copies** are not touched by the command: a Neo4j projection (`aci projection-remote --rebuild`), files
   written by earlier exports, and backups taken before step 5. Remove or expire them according to what was agreed.

Other tenants are not read or written: the test compares another tenant's row counts and an answer before and after
(`tests/integration/test_offboard.py`). A second test fails if a new tenant table is added without being listed.

Not provided: partial removal (one source, one period), and proof of deletion beyond the command's own report.
In this repository both tenants are synthetic.
