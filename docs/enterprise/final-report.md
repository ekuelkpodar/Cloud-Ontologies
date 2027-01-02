# Enterprise extension — report at the current checkpoint

This is a checkpoint report, not a completion claim. Each of the 15 workstreams has a first working slice with
executable tests, and each has work left that is listed below and, in full, in `requirements-matrix.md`.
Nothing here was verified against a real cloud, cluster, identity provider or counterpart service.

- Branch: `claude/awesome-planck-usnett`. Baseline (M0): commit `ba9fb79`. `main` was not changed by this work.
- No cloud, cluster, tenant, identity provider or sibling service was contacted. No sibling repository was modified.
- Deployment label: development / fixture-tested. Readiness decision: no-go beyond a workstation (`readiness.md`).

## Tests, baseline and now

| Suite | Command | Baseline (`ba9fb79`) | Now |
|---|---|---|---|
| Lint, types, tests on SQLite, generated-docs check | `make ci` | 478 tests, exit 0 | 681 tests, exit 0 |
| PostgreSQL lane (throwaway local server) | `ACI_TEST_POSTGRES_URL=$(scripts/pg-local.sh start \| tail -1) pytest tests -m postgres` | 49 passed | 51 passed (last run after migration 0012) |
| Browser tests | `cd apps/web && npm run build && npm run e2e` | 15 passed | 17 passed |
| Original offline demo | `make demo` | all checks passed | all checks passed, unchanged |
| End-to-end walk | `make enterprise-scenario` | did not exist | 15 steps: 9 done, 6 partly done, 0 not done |
| Benchmark roll-up | `make enterprise-benchmarks` | did not exist | 60 synthetic measurements; 9 of 9 targets NOT EVALUATED |

Known skips: the OPA tests are skipped where the pinned binary from `make opa` is absent and are reported as
skipped. No test is disabled or marked expected-to-fail.

## Requirements table

Results are from running each command on 2026-12-29. "Maturity" uses the labels of the brief.

| WS | Implemented files | Test / evidence command | Actual result | Maturity | Residual risk | Next action |
|---|---|---|---|---|---|---|
| W01 live discovery | `packages/aci/connectors/live.py`, `docs/enterprise/live-collection.md` | `pytest tests/contract/test_live_transports.py` | 9 passed | mock-tested; never run against a provider | response shapes are from documentation, not from a live answer; no OCI adapter; no watch or incremental sync | an operator names an account and grants read-only access; run one scan there and compare with its console |
| W02 telemetry ingestion | `packages/aci/ingestion/bus.py` (ingest log), `cloudevents.py`, migration 0007, `/v1/ingest/*` | `pytest tests/integration/test_ingest_log.py tests/e2e/test_api_ingest.py` | 15 passed | tested locally (SQLite and PostgreSQL) | no OTLP or Prometheus receiver; the CloudEvents route takes this platform's own event type only and no outside producer has used it; no broker; no load figure | choose a broker by ADR; send to the CloudEvents route from a real producer; measure throughput on a deployed store |
| W03 authentication and authorization | `packages/aci/api/auth.py`, `packages/aci/api/access.py` | `pytest tests/unit/test_auth_oidc.py tests/e2e/test_api_identity.py tests/e2e/test_route_permissions.py` | 19 passed | offline: keys generated in tests | no identity provider contacted; no browser login; older routes use coarse permissions; no mutual TLS | connect a test identity provider; name a permission on every older route |
| W04 twin calibration | `packages/aci/twin/calibrate.py`, `/v1/twin/calibrations`, `/v1/twin/models` | `pytest tests/unit/test_twin_calibration.py tests/e2e/test_api_calibration.py tests/e2e/test_api_governance_basis.py` | 12 passed | tested on generated ground truth only | no measured data, so every model stays gated for high-risk use; each proposal records the gate's answer, and simulated proposals are not blocked by it | obtain measured latency and throughput from an authorized system |
| W05 graph at scale | `packages/aci/graph/sparse.py`, `/v1/graph/analytics`, `scripts/bench_graph_scale.py` | `pytest tests/unit/test_graph_sparse.py tests/e2e/test_api_graph_analytics.py`; `benchmarks/graph-scale.json` | 18 passed (including a failure-domain query checked against NetworkX); 10k, 100k and 1M generated nodes measured in one process | tested locally; generated graphs | no asynchronous jobs; generated graphs are not an observed estate | job queue for long analytics; measure on a real snapshot |
| W06 structural anomalies | `packages/aci/graph/anomaly.py`, `anomaly_eval.py`, `findings.py`, `/v1/findings/structural*` | `pytest tests/unit/test_graph_anomaly.py tests/unit/test_structural_findings.py tests/e2e/test_api_structural_findings.py`; `benchmarks/structural-anomalies.json` | 16 passed; precision 0.28 on undeclared partial scans, 0.5 on access changes; recall high by construction; a concentration built over several steps reported in 20 of 20 generated cases | tested on generated cases | real change mixes are unknown; three detectors have no labelled case; gradual change slower than the history supplied is missed (0 of 20) | label real change history; feed findings to planning inputs |
| W07 spectral and topology | `packages/aci/graph/spectral.py` | `pytest tests/unit/test_graph_spectral.py` | 11 passed | tested locally | no persistent homology; operational meaning of the measures is unvalidated | decide by ADR whether homology is worth a dependency |
| W08 cascade simulation | `packages/aci/twin/cascade.py`, `/v1/cascades/simulations` | `pytest tests/unit/test_cascade.py tests/e2e/test_api_cascade.py` | 13 passed | tested on hand-computable networks | derived models use default delays and recovery; no lab validation (none authorized) | review inferred dependencies; calibrate delays from incident history |
| W09 multi-resource planning | `packages/aci/twin/optimize.py`, `/v1/plans/resources` | `pytest tests/unit/test_optimize.py tests/e2e/test_api_resource_plan.py` | 9 passed | tested on hand-solvable problems | problems are hand-written, not derived from the estate; no savings claim | derive a problem from a snapshot; connect a plan to the proposal flow |
| W10 incident remediation | `packages/aci/governance/runbooks.py`, `incident_eval.py`, `/v1/runbooks`, `/v1/incidents` | `pytest tests/unit/test_runbooks.py tests/e2e/test_api_incidents.py tests/unit/test_incident_replay.py`; `scripts/eval_incident_replay.py` | 11 passed; 800 generated incidents answered as designed; cause missed in 200 of 200 blind-spot cases, all ending in abstention | tested on fixtures and generated incidents | four of five runbooks have no adapter; the replay is generated, so accuracy on real incidents is NOT EVALUATED; a failure with no recorded health or more than four steps away is not seen | build a reviewed replay set from real incidents; read alert streams |
| W11 security posture | `packages/aci/security/posture.py`, `imports.py`, `/v1/posture/*`, `/v1/findings/external` | `pytest tests/unit/test_posture.py tests/e2e/test_api_posture.py` | 7 passed; demo estate: 10 pass, 6 fail, 21 unknown; kept evaluations report what changed since the last (migration 0013) | tested on fixtures | nine rules only; no identity, network or encryption facts collected; no control catalogue mapped | verify the text and licence of one catalogue; collect the missing facts |
| W12 ecosystem integration | `packages/aci/integrations/decisions.py`, `outbound.py`, `packages/aci/security/imports.py` | `pytest tests/contract/test_enterprise_integrations.py` | 4 passed | fixture-tested | both contracts are this platform's own; no counterpart produces or consumes them | agree the contracts with the sibling projects' owner; run a consumer test there |
| W13 execution adapters | `packages/aci/governance/execution.py` | `pytest tests/unit/test_execution_plane.py` | 3 passed (mock client) | implemented but unverified | not connected to the service; no client, credentials or lab | an authorized disposable namespace, a budget and a reviewer |
| W14 benchmarks | `scripts/enterprise_benchmarks.py`, `docs/enterprise/benchmarks/`, `packages/aci/api/evidence.py` (`GET /v1/benchmarks/enterprise`) | `make enterprise-benchmarks`; `pytest tests/unit/test_enterprise_benchmarks.py tests/e2e/test_api_benchmarks.py` | 4 passed; 96 results, 0 of 9 targets evaluated | synthetic only | no independent labels exist for any target | assemble independently labelled holdouts |
| W15 reliability and security | `tests/e2e/test_enterprise_hardening.py`, `scripts/dependency_inventory.py`, `scripts/secret_scan.py`, `docs/enterprise/readiness.md`, `docs/enterprise/dependencies.md` | `pytest tests/e2e/test_enterprise_hardening.py tests/e2e/test_enterprise_scenario.py tests/unit/test_secret_scan.py tests/unit/test_dependency_inventory.py`; `make ci` | 10 passed; credential-pattern check: 0 findings in tracked files | tested locally (negative tests) | no failover, restore drill, tracing, vulnerability scanner or signed builds; the credential check covers the working tree, not history; no independent review | operator supplies RPO/RTO and an environment; add a vulnerability scanner to CI |

## What was measured, and on what

Every figure is synthetic. See `benchmarks/report.md` for units, denominators and scope.

- Graph queries: 95th percentile under 1 ms for bounded reach and neighbourhood queries on a generated graph of
  1,000,000 nodes, one process, 4 CPUs, one run.
- Structural detectors: precision and recall per detector on generated estates with injected changes.
- API timings: in-process test client on the demo estate, no network and no concurrency.
- Forecast error on the demo's synthetic demand series is under the brief's 15% target and is given no verdict,
  because the target is about real held-out demand.

Not measured at all: inventory recall, dependency precision and recall, twin error against measurements, cost
improvement, ingestion throughput, anything on a deployed system.

## Web client

Nineteen views. Added: "Benchmarks" (the committed benchmark report as recorded, served by `GET /v1/benchmarks/enterprise`; no target is shown as met), "Planning studio" (a stated problem in, a plan or an abstention out; its opening example is labelled as made-up figures), "Graph structure" (size, pieces, single points, most relied upon and the thinnest
place of the recorded graph, each said not to be a risk score), "Ingestion & calibration" (the event queue and the twin model registry, both empty on
the demo estate and said to be so, with a form that fits the twin to an observations file and records the run), "Security posture" (with a form to accept a failure for a limited time), "Incidents & drift" (with acknowledge,
dismiss-with-reason and reopen for findings, time-limited suppressions of one kind of finding or of one subject, and a form to record an incident and read the advice) and
"Failure scenarios" (one stopped resource on the model derived from the graph, or a scenario on a model written out by the user). Not built: a readiness view (the readiness page is a document, not data the API serves); a planning problem built from
the tenant's own records; cascade interventions on the model derived from the graph (on a supplied model the page has them).
Of those, interventions on the derived model are reachable through the API only.

## Not done against the brief's definition of done

- Vocabulary release 0.2.0 added six classes for the new concepts, with shapes, examples and three queries.
  Stored findings, exceptions, incidents, models and proposals are projected as RDF and validated; scenarios,
  plans, posture answers and graph measures are not stored, so for those the shapes and query run on
  hand-written examples only (`ontology-crosswalk.md`).
- CLI: `aci posture`, `drift`, `runbooks`, `incident`, `cascade`, `plan` and `calibrate` exist and record nothing; triage, exceptions and recording a calibration run have no command.
- No architecture diagram, policy reference or independent-label methodology document was written for the extension.
- The remainders listed per row above and in `requirements-matrix.md`.

## Commands for an operator

Verify the offline system (contacts nothing):

    make setup && make validate && make demo && make ci
    make enterprise-scenario && make enterprise-benchmarks

Inspect the upgrade path: migrations `packages/aci/store/migrations/0001…0012` apply in order on start; the
PostgreSQL lane above runs them on a throwaway server.

Configure authorized read-only collection: follow `docs/enterprise/live-collection.md`. It needs an explicit
profile, an allow-listed host and the operator's written permission. It was never run here.

Request gated lab validation: see "What an operator would have to supply" in `readiness.md`. Lab modes are
refused by the service today, and turning them on is a decision for the owner, not a configuration default.
