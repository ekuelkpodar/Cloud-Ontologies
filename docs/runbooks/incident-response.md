# Runbook — something is wrong: first steps

For a suspected wrong change, data seen by the wrong tenant, or a leaked token. In this release the system changes
only isolated synthetic rows and listens on loopback, which limits what an incident can be; the steps are the same.

**1. Stop changes (seconds).** `PUT /v1/governance {"kill_switch": true}` as a human operator of the tenant. Every
later propose, approve and execute step is denied by policy; a change in flight stops before its next step. The
switch and its previous value are written to the audit trail. To stop everything for all tenants, stop the API.

**2. Preserve (minutes).** Back the store up before touching anything: `aci backup --data-dir … --out …`
(`backup-restore.md`). Keep the API's log output. Do not restart with `--fresh` and do not offboard a tenant now.

**3. Establish what happened.**
- A change: `GET /v1/decisions/{id}` gives the request, the snapshot, the simulation, every policy decision with its
  input digest, approvals, execution steps, verification and rollback. Question 17 re-checks whether the decision can
  be reproduced.
- Refused attempts and mode changes: `GET /v1/governance/audit`.
- What was believed at the time: ask any question with `known_at` set to the moment of the decision.
- Data crossing tenants: every read is filtered by the tenant of the token. If one tenant saw another's data, record
  the request and response exactly; that is a defect of the highest severity, and
  `tests/integration/test_isolation_question.py` and the tenant checks in `tests/e2e/` are the place to reproduce it.

**4. Contain a leaked credential.** This release has no real credentials: the only identities are fixed, public demo
strings, accepted only when the API runs with `ACI_AUTH=demo` on loopback. They must never be reachable from another
machine. A deployment with a real identity provider revokes there; the API holds no sessions.

**5. Recover.** A simulated change is undone by its recorded rollback, or by a new governed change from a current
snapshot (`halted-action.md`). Restore from backup only into a new directory, and compare before switching.

**6. Afterwards.** Write down the timeline from the audit rows (they carry times and actors), what was decided, and
what will change. Clear the kill switch only when the cause is understood; clearing it is audited too.

**Not provided:** alerting, paging, a log of read requests (only writes and decisions are recorded), signed audit
rows (an administrator of the database can alter them), and any real authentication (see step 4).
