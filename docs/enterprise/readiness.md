# Readiness assessment

Deployment label: **development / fixture-tested**. Not lab-verified, not staging-verified, not production-approved.
This page makes no claim of SOC 2, ISO 27001, HIPAA, GDPR or any other certification or compliance; none was assessed.

Decision today: **no-go for any environment that holds real data or can change real systems.** The offline demo
and the test suites are fit for evaluation on a workstation.

## Go / no-go checklist

| Area | Evidence that exists | State | What blocks a "go" |
|---|---|---|---|
| Identity | OIDC bearer verification with a local key set in tests (`tests/unit/test_auth_oidc.py`); demo identities otherwise | fixture-tested | no identity provider was ever contacted; no browser login; no mutual TLS between services |
| Authorization | every versioned route refuses a request without credentials and with a bad token (`tests/e2e/test_enterprise_hardening.py`); one table of the permission each route needs, enforced before the handler, with undeclared routes refused (`tests/e2e/test_route_permissions.py`); cross-tenant tests | tested locally | an access review by the operator; not every older route names a fine-grained permission |
| Tenant isolation | cross-tenant tests per route; `tests/integration/test_offboard.py` covers every tenant table | tested locally | an independent review; no test on a shared production store |
| Input handling | hostile identifiers, oversized and deeply nested bodies give 404/422 and never a server error; property tests on the typed checks | tested locally | fuzzing of the provider parsers on real payloads |
| Policy | fail-closed policy tests; OPA on loopback (`tests/integration/test_opa.py`, skipped without the pinned binary) | tested locally | policy review by the operator; the policy engine stays loopback-only (ADR 0005) |
| Execution | simulated executor only; admission check and lab adapter with a mock client (`tests/unit/test_execution_plane.py`) | implemented but unverified | no lab is authorized; short-lived executor credentials do not exist; the adapter is not connected |
| Live collection | read-only transports behind explicit opt-in profiles, replayed from recorded fixtures | fixture-tested | credentials and written permission for a named account; no live read was ever attempted |
| Telemetry ingestion | ingest log with checkpoints and deduplication | tested locally | no broker, no OTLP/Prometheus receiver, no load test |
| Store | SQLite and PostgreSQL run the same migrations (51 PostgreSQL tests on a throwaway local server) | tested locally | high availability, failover, point-in-time recovery and a restore drill on a deployed database: none exists |
| Backups | `docs/runbooks/backup-restore.md`; projections rebuild from the event store | tested locally (rebuild only) | no backup schedule, encryption or restore evidence; RPO and RTO are not defined with an operator |
| Observability | health endpoints; ingestion reports with redaction counts | partial | no OpenTelemetry traces or metrics pipeline; no alerts; no SLO or error budget defined |
| Supply chain | pinned `requirements.lock` and `package-lock.json`; `dependencies.cdx.json` and `dependencies.md` list all 183 pinned packages with their self-declared licences (`make dependency-inventory`; `make ci` fails when it no longer matches the lock files); licences of the aligned vocabularies are in `docs/sources.md`; `scripts/secret_scan.py` checks every tracked file for credential-shaped text and `make ci` fails on a match | partial | the inventory is not validated against the official CycloneDX schema and is not a legal review; five packages declare MPL or LGPL terms and are listed for a person to read; advisories are checked by a separate weekly workflow (`advisories.yml`: `pip-audit` and `npm audit` on the lock files; first hosted run passed on 2026-12-30), not on every push and not for the container base image; the first manual run on 2026-12-30 found no advisory for the 59 Python packages and two for the web build tool, cleared by moving Vite from 5.4.21 to 6.4.6; a pass says nothing about advisories published later; the secret check is a pattern check (CI reads the working tree; the history mode is run by hand) and not proof of absence; no signed or attested build, no inventory of the container base image |
| Deployment | compose profile on loopback (`scripts/compose-smoke.sh`, CI `compose` job); lab manifests never applied | tested locally (compose) | no hardened deployment template was applied anywhere; no graceful-shutdown or resource-limit evidence |
| Fault injection | lost acknowledgement, restart mid-execution, stale evidence, duplicate delivery, policy outage (unit and integration tests) | tested locally | process-crash, network-partition and database-outage drills on a deployed stack |
| Benchmarks | `make enterprise-benchmarks` → `benchmarks/report.md`: 60 synthetic measurements, 9 of 9 targets NOT EVALUATED | synthetic only | independent or measured data for every target |
| Security posture rules | seven rules on recorded facts; no control catalogue mapped | fixture-tested | verified text and licence of any catalogue to be mapped; identity, network and encryption facts are not collected |
| Runbooks | `docs/runbooks/` (12 documents); incident flow gives advice only | written, not drilled | drills with the on-call team |

## Threat-model traceability for the enterprise additions

The standing threat model is `docs/threat-model.md`. Controls added by the enterprise work and the tests that hold them:

| Abuse case | Control | Test |
|---|---|---|
| A caller names another tenant in a body or envelope | tenant comes from the verified identity; envelopes carry a derived opaque reference; a mismatch refuses the whole envelope | `tests/contract/test_enterprise_integrations.py`, `tests/e2e/test_api_posture.py`, `tests/e2e/test_api_incidents.py` |
| Text in a resource name or log tries to steer a decision | names are echoed as data; runbook choice depends on typed evidence only | `tests/unit/test_runbooks.py` |
| An intent-level ALLOW is taken as authorization | only a decision bound to tenant, digest, version, step and scope is accepted, once; even then nothing is dispatched | `tests/contract/test_enterprise_integrations.py` |
| A decision or approval is replayed or altered | replay record; integrity tag; digest over the whole plan | same, and `tests/unit/test_execution_plane.py` |
| The proposer approves their own change | admission requires an approver other than the proposer | `tests/unit/test_execution_plane.py`, `tests/integration/test_governance.py` |
| A lost answer leads to a second effect | one patch under the expected version; reconciliation by reading; no retry | `tests/unit/test_execution_plane.py` |
| Compensation overwrites someone else's change | compensation only when the target is still as this operation left it | `tests/unit/test_execution_plane.py` |
| Missing data is read as compliant or safe | posture answers unknown or stale; incidents abstain; plans abstain | `tests/unit/test_posture.py`, `tests/unit/test_runbooks.py`, `tests/unit/test_optimize.py` |
| An exception hides a failure | an exception marks the failure accepted, expires, and never becomes a pass | `tests/e2e/test_api_posture.py` |
| An imported finding carries a secret or payload | fixed short fields only; credential-like titles are rejected | `tests/contract/test_enterprise_integrations.py` |
| A counterpart service is down or answers in another version | bounded retries, circuit breaker, version check, degraded result | `tests/contract/test_enterprise_integrations.py` |
| Hostile identifiers (traversal, injection, metadata addresses) | parameterized queries and typed models; 404/422 | `tests/e2e/test_enterprise_hardening.py` |

## What an operator would have to supply before this assessment can change

1. A named, authorized environment (accounts, cluster, identity provider) and written scope for read-only collection.
2. RPO, RTO and service-level objectives, and a deployed store to run restore and failover drills against.
3. Independent labeled data for the benchmark targets.
4. A lab with a disposable namespace for the one registered execution operation, with a budget and a reviewer.
5. An independent security review of the governance and execution paths.
