# Implementation status ledger

Branch: `claude/awesome-planck-usnett` · Updated at each milestone · Spec: `docs/implementation-brief.md`

Status vocabulary: **tested locally** (executed here) · **fixture-tested** (executed against recorded
synthetic fixtures only) · **implemented, unverified** · **blocked** · **planned**.

## Environment baseline (M0)

| Item | Finding |
|---|---|
| Repository at start | `README.md` only (one line); no tests, manifests or CI → baseline: 0 tests, 0 failures |
| Toolchain | Python 3.13.18, uv, Node 22.23.5 / npm 10.9.9, Chromium + Playwright preinstalled, PostgreSQL 16 binaries, Java |
| Docker | client and daemon installed; the daemon is not running by default and can be started by hand (used once, 2026-12-21, to verify the Compose profile) |
| Network | package registries and public GitHub reads allowed; demo runtime is offline |
| Credentials | none used, none required |
| Sibling repos | inspected read-only at pinned commits, see `docs/integrations/inspection-2026-12-20.md` |

## Milestones

| ID | Scope | Status | Evidence (command → result) |
|---|---|---|---|
| M0 | Baseline, skeleton, harness | tested locally | `make test` |
| M1 | Ontology, shapes, mappings, fixture graph, vocabulary docs | tested locally | `make validate`, `tests/semantic` |
| M2 | Event history, bitemporal, provider packs, projection | fixture-tested | `pytest tests -m postgres` → 49 passed on local PostgreSQL 16; SQLite in the main suite |
| M3 | API, CLI, interactive graph | tested locally | `tests/e2e`, `apps/web` `npm run e2e` → 9 passed |
| M4 | Twin and simulation | tested locally (synthetic) | `tests/unit/test_twin.py`, `tests/integration/test_scenarios.py`: 2,400 backlog, 9-pool bound, soft fallback, conservation, isolation (`a96dcc7`) |
| M5 | Forecasts and optimization | tested locally (synthetic) | `make benchmark` → `experiments/benchmarks/report.md`; uncertainty, no-feasible-plan, honest baseline tests (`a96dcc7`, `02eee6e`) |
| M6 | Governance boundary, simulated execution | tested locally (simulated only) | `tests/integration/test_governance.py` (41), `test_opa.py` (3, real OPA): allowed, pending, denied, interrupted, compensated (`8459b7b`) |
| M7 | Optional integrations | fixture-tested / implemented but unverified | `tests/contract/test_integrations.py` (10); matrix in `docs/integrations/status.md`; compose profile run by `scripts/compose-smoke.sh`; kind manifests never applied |
| M8 | Release hardening | tested locally and on hosted CI | `docs/test-results.md`: 448 passed (SQLite) + 49 (PostgreSQL); mypy clean; `make ci`, `make demo` pass; GitHub Actions `ci` green on `8c8e6b2` |

## Requirement ledger

| Req | Milestone | Implementation | Test | Outcome | Remaining |
|---|---|---|---|---|---|
| §5.1 identity tuple, opaque IDs, tenant separation | M0 | `packages/ucio/identity.py` | `tests/unit/test_identity.py` | tested locally (9) | alias/merge events → M2 |
| §5.1 namespaces, versionIRI, deprecations, migration | M1 | `ontology/core/ucio-core.ttl`, `packages/ucio/vocab.py` | `tests/semantic/test_vocabulary.py` | tested locally | |
| §5.2 30 domain modules, depth marked | M1 | `ontology/modules/*.ttl`, `ontology/examples/*.ttl` | `tests/semantic/test_vocabulary.py` | tested locally (20 core / 10 extension) | |
| §5.3 relationship registry | M1 | `ontology/core/ucio-core.ttl`, `packages/contracts/registry.json` | `tests/semantic/test_vocabulary.py` | tested locally | |
| §5.4 executable example | M1 | `ontology/examples/freight-booking.ttl` | `tests/semantic/test_queries.py` | tested locally | |
| §5.5 bounded entailment, derivations, retraction | M1 | `packages/ucio/reasoning.py` | `tests/semantic/test_reasoning.py` | tested locally, cross-checked with `owlrl` | |
| §5.5 SHACL, validate→infer→validate, repair hints | M1 | `ontology/shapes/ucio-shapes.ttl`, `packages/ucio/validation.py` | `tests/semantic/test_shapes.py` | tested locally (29 negative cases, reason asserted) | |
| §5.5 external alignments | M1 | `ontology/mappings/alignments.ttl` | parse test | W3C and CoCoOn terms found declared in the published vocabularies (`scripts/check-alignments.py`, opt-in, network); FOCUS column identifiers and OpenTelemetry attribute names read in the published specifications (`docs/sources.md`) | TOSCA and STIX publish no RDF vocabulary: unchecked |
| §6.2 envelope, redaction, quarantine, idempotency | M2 | `packages/aci/ingestion/{envelope,redaction,pipeline}.py` | `tests/integration/test_ingestion.py` | fixture-tested | |
| §6.2 bitemporal history, late correction, deletion | M2 | `packages/aci/store/history.py` | `tests/integration/test_bitemporal.py` (golden replay, half-open bounds, hypothesis invariants) | tested locally | |
| §6.1 collection contract (pagination, throttling, access denied, partial, resume) | M2 | `packages/aci/connectors/collect.py` | `test_ingestion.py` | fixture-tested (recorded transport only) | live transports: not implemented; none verified |
| §6.1 provider packs AWS / Azure / Google Cloud / OCI, 6 families each | M2 | `ontology/mappings/*.yaml`, `packages/aci/connectors/mapping.py` | `test_ingestion.py` | fixture-tested; type strings checked against live docs per kind (`docs/sources.md`) | |
| §6.2 Kubernetes mapper (UID identity, owner refs, Secrets refused) | M2 | `packages/aci/connectors/kubernetes.py` | `test_ingestion.py` | fixture-tested; no cluster contacted | |
| §6.2 traces → window-scoped `calls`, candidate rule | M2 | `connectors/otel.py`, `graph/inference.py` | `test_ingestion.py` | fixture-tested | |
| Terraform desired state, FOCUS-shaped billing, metrics store | M2 | `connectors/{terraform,billing}.py`, `store/metrics.py` | `test_ingestion.py` | fixture-tested | cost allocation rules → M5 |
| Tenant isolation (same names + native ids in two tenants) | M2 | pipeline, `graph/view.py` | `test_ingestion.py::test_same_names_and_native_ids_in_two_tenants_never_join` | tested locally | API-level isolation → M3 |
| Projection: outbox, checkpoint, lag, rebuild, verify | M2 | `packages/aci/graph/projection.py` | `test_ingestion.py::test_projection_lags_catches_up_and_rebuilds_identically` | tested locally | Neo4j projection: see below |
| RDF slice conforms to shapes (validate → infer → validate) | M2 | `packages/aci/graph/rdf.py` | `test_ingestion.py::test_rdf_slice_of_each_tenant_conforms_and_answers_sparql` | tested locally | |
| Dependency evaluation (hard/soft/fallback/ANY group/condition scope) | M2 | `packages/aci/graph/view.py` | `test_ingestion.py::test_dependency_semantics_hard_soft_fallback_and_groups` | tested locally | fallback capacity check → M4 twin |
| PostgreSQL profile | M2 | `packages/aci/store/db.py`, `scripts/pg-local.sh` | `tests/integration/test_postgres.py` | tested locally against local PostgreSQL 16 (skipped unless `ACI_TEST_POSTGRES_URL` is set) | |

## Known gaps after M2
- Identity merges are applied in views (added after M8); alias decisions are recorded only (ADR 0008).
- No live connector exists; nothing in this repository can contact a provider or cluster.


## Later milestones (M3–M8) — requirement ledger

| Req | Implementation | Test | Outcome | Remaining |
|---|---|---|---|---|
| §12 API, tenant from principal, problem+json | `packages/aci/api/` | `tests/e2e/test_api*.py` | tested locally | real identity provider |
| §12 CLI | `packages/aci/cli/` | `tests/e2e/test_cli*.py` | tested locally | |
| §7 18 competency questions | `packages/aci/api/questions.py`, `ontology/queries/` | integration + semantic tests; `docs/competency-queries.md` | tested locally | |
| §8 twin, scenarios, replay | `packages/aci/twin/{des,fluid,scenario,experiments}.py` | `tests/unit/test_twin.py`, `tests/integration/test_scenarios.py` | tested locally (synthetic) | calibration against any real system |
| §8.3 UNDE adapter | `packages/aci/integrations/unde.py` | `tests/contract` | fixture-tested (engine not installed) | run against installed `unde` |
| §9 forecast, controllers, plans | `packages/aci/twin/{forecast,controllers,plans}.py` | `tests/unit/test_forecast.py`, `tests/integration/test_benchmark.py` | tested locally (synthetic) | tree model never trained; 15 % cost target not met |
| §10 governance lifecycle, fail closed | `packages/aci/governance/`, `policies/` | `tests/integration/test_governance.py`, `test_opa.py` | tested locally (simulated) | lab executor (not authorized) |
| §10 AEGIS boundary | `packages/aci/governance/policy.py::AegisAdapter` | `tests/contract` | implemented but unverified (decision words cross-checked against the sibling's policy, offline) | exchange with a running AEGIS |
| §11 typed capabilities, no model | `packages/aci/agent/` | `tests/e2e/test_api_ops.py` | tested locally | |
| §13 web client | `apps/web/` | `apps/web/e2e/*.test.cjs` | tested locally (15 browser tests) | gaps listed in `docs/limitations.md` |
| §14 measurement targets | — | — | see `docs/limitations.md` | independent labelled corpus |
| §15 final demonstration | `packages/aci/cli/ops.py::cmd_demo` | `tests/e2e/test_cli_ops.py` | tested locally | |
| Deliverable documents | `README.md`, `docs/` | `scripts/build_docs.py --check` in `make ci` | tested locally | |
| CI | `.github/workflows/ci.yml` | GitHub Actions | tested on hosted runners (green on `8c8e6b2`) | |
| Compose / kind | `deploy/` | `scripts/compose-smoke.sh` (compose); static parse test only (kind) | compose: tested locally and on hosted CI; kind: implemented but unverified | kind manifests never applied (no cluster is authorized) |

## Contact with external systems

None. No cloud, cluster, tenant, sibling service or external model was contacted, and no real resource was changed.
Network use was limited to package installs, read-only clones of the sibling repositories, one checksum-verified
download of the OPA binary into the git-ignored `.tools/`, reads of public vendor and standards documentation
(`docs/sources.md`), and container image pulls for the local compose check.

## After M8 (resume list, 2026-12-20)

| Item | Implementation | Test | Outcome |
|---|---|---|---|
| Identity merges applied in views | `packages/aci/graph/view.py`, `api/service.py::resource_detail`, `ingestion/pipeline.py` | `tests/integration/test_identity_merge.py` (4) | tested locally (SQLite and PostgreSQL) |
| Governance, scenarios, merges on PostgreSQL | `tests/integration/test_postgres.py` | 43 passed | tested locally |
| Type checking | whole of `packages/` | `make typecheck`, in `make ci` | tested locally (0 errors) |
| Network Dynamics Engine cross-check | `scripts/unde-crosscheck.sh`, `scripts/unde_live_check.py` | run once against 0.1.0 | tested locally (opt-in) |
| Offline API reference | `packages/aci/api/docs_page.py` | `tests/e2e/test_api_ops.py`, browser test | tested locally |
| Verification with missing demand evidence halts | `packages/aci/governance/service.py::_verify` | `tests/integration/test_governance.py` | tested locally |
| Web: questions, integrations, forecast evaluation, auto-refresh | `apps/web/src/views/` | `apps/web/e2e/more.test.cjs` | tested locally |
| Hosted CI | `.github/workflows/ci.yml` | GitHub Actions run on `8c8e6b2` | fast, slow and web jobs succeeded |
| HTTP operations walkthrough on PostgreSQL | `tests/integration/test_postgres.py` | 45 passed in the lane | tested locally |
| RDF slice follows merges | `packages/aci/graph/rdf.py` (via the view) | `tests/integration/test_identity_merge.py` | tested locally |
| Provider type strings against live documentation | `ontology/mappings/*.yaml` per-kind `status` | `tests/integration/test_ingestion.py`; `docs/sources.md` | 23 type-verified, 3 not-in-docs, 10 OCI provisional; record fields read for AWS, Azure, OCI, Kubernetes |
| CQ15 as a background job (`wait_seconds`) | `packages/aci/api/app.py`, `questions.py` | `tests/e2e/test_api_ops.py::test_cq15_as_a_background_job` | tested locally |
| OCI kinds match in any casing | `packages/aci/connectors/mapping.py` (`kind_match`) | `tests/integration/test_ingestion.py` | tested locally |
| AWS pack accepts API form and delivered form | `packages/aci/connectors/mapping.py` (`record.accept`) | `tests/integration/test_ingestion.py` | tested locally |
| `null: unknown` honoured (was silently ignored) | `packages/aci/connectors/mapping.py` | `tests/integration/test_ingestion.py` | tested locally |
| Web: CQ15 polled as a job | `apps/web/src/views/Questions.tsx` | `apps/web/e2e/more.test.cjs` | tested locally |
| Job progress (done/total) for benchmark and plan-comparison jobs | `packages/aci/twin/experiments.py`, migration `0004_job_progress.sql`, `apps/web/src/components/Ops.tsx` | `tests/integration/test_benchmark.py`, `tests/e2e/test_api_ops.py`, `apps/web/e2e/more.test.cjs` | tested locally |
| Labelled-corpus scorer | `packages/aci/quality/corpus.py`, `aci score-labels`, `docs/labelled-corpus.md` | `tests/integration/test_corpus_score.py` | tested locally; **no independent corpus exists, targets not measured** |
| Cache clusters, blob containers, site functions from their own APIs | `ontology/mappings/aws-elasticache.yaml`, `azure-arm.yaml` | `tests/integration/test_ingestion.py` | fixture-tested |
| Nested attribute paths against vendor references | `docs/sources.md` | — | AWS, Azure, Google Cloud, Kubernetes confirmed (1 fix); OCI `additionalDetails` keys unconfirmed |
| Compose profile, SQLite and PostgreSQL | `deploy/compose.yaml`, `deploy/Dockerfile`, `aci serve --database-url` | `scripts/compose-smoke.sh` in three modes: SQLite, PostgreSQL, and the suite minus the PostgreSQL lane inside the image without network (CI job `compose`) | tested locally |
| Kubernetes mapper fields against the API reference | `docs/sources.md` | — | all fields read verbatim |
| Lookup by alias | `packages/aci/graph/aliases.py`, `POST /v1/aliases/lookup` | `tests/integration/test_alias_lookup.py`, `tests/e2e/test_api_graph.py` | tested locally |
| Alias decisions: recorded, never applied | `docs/adr/0008-aliases-are-recorded-not-applied.md` | — | decided |
| Trace mapper accepts the current peer attribute name | `packages/aci/connectors/otel.py` (`server.service.name`, then the deprecated `service.peer.name`, `peer.service`; disagreement is counted, never resolved) | `tests/integration/test_ingestion.py` | fixture-tested |
| External alignments against published vocabularies | `ontology/mappings/alignments.ttl`, `scripts/check-alignments.py` | run 2026-12-22: 6 of 6 RDF terms declared | checked (opt-in, network); FOCUS and OpenTelemetry read by hand; TOSCA, STIX unchecked |
| CLI on PostgreSQL | `packages/aci/cli/main.py` (`--database-url` on every command; a non-empty server database is refused, never erased) | `tests/integration/test_postgres.py::test_cli_on_postgresql` (ingest, question, rebuild, simulate + replay, full demonstration) | tested locally |
| Neighbourhood and impact follow identity merges | `packages/aci/api/app.py` (an absorbed id is answered with the surviving record and `requested`), `apps/web/src/views/DependencyMap.tsx` | `tests/integration/test_identity_merge.py::test_api_neighbourhood_and_impact_follow_a_merge`, `apps/web/e2e/merge.test.cjs` | tested locally (found by the new browser test: the map was empty for an absorbed id) |
| Web: typed capabilities view | `apps/web/src/views/Capabilities.tsx` | `apps/web/e2e/capabilities.test.cjs` (1280 px and 390 px) | tested locally |
| Neo4j projection through the outbox | `packages/aci/graph/remote.py` (`RemoteProjector`, `Neo4jHttpSink`), `aci projection-remote`, compose profile `neo4j` | `tests/integration/test_remote_projection.py` (5, in-memory sink); `scripts/compose-smoke.sh neo4j` against Neo4j 5.26 (10 checks; CI job `compose`) | tested locally |
| New SQLite store files are owner-only | `packages/aci/store/db.py` | `tests/unit/test_db_permissions.py` | tested locally |
| Sibling contract cross-checks (opt-in, offline, on copies) | `scripts/defense-crosscheck.sh`, `scripts/aegis-crosscheck.sh` | run 2026-12-22: defense reader accepted 71 + 41 records, refused wrong tenant and extra fields; AEGIS gateway policy answers interpreted, never dispatched | tested locally (opt-in); no sibling service run, no sibling file changed |
| Re-audit of the brief (2026-12-22): five gaps closed | stale-projection denial in both policy engines; `snapshot_id` in every answer; `scope` filter (API and explorer); ingestion idempotency key bound to the request; request quota tested | `tests/integration/test_governance.py::test_stale_projection`, `test_opa.py`, `tests/e2e/test_api_graph.py`, `apps/web/e2e/walkthrough.test.cjs` | tested locally; 21 further gaps listed in `docs/limitations.md` |
| Conflict decisions | `POST /v1/conflicts/{id}/decisions` (prefer / both-valid / reopen), append-only `conflict_resolutions`; statements never change | `tests/e2e/test_api_audit_and_conflicts.py` | tested locally |
| Governance audit trail | refused requests and mode / kill-switch changes with previous value; `GET /v1/governance/audit` | same file | tested locally (rows unsigned) |
| Backup, tenant offboarding, job recovery | `aci backup`, `aci offboard` (dry run unless `--confirm <tenant>`), jobs orphaned by a restart marked failed | `tests/integration/test_offboard.py`, `test_scenarios.py` | tested locally on SQLite; PostgreSQL dump/restore implemented but unverified |
| Operational runbooks | backup-restore, tenant-offboarding, retention, failed-ingestion, telemetry-delay, model-drift, policy-outage, incident-response | read against the code; commands in the first two are tested | documentation; retention and drift monitoring are not implemented |
| Run manifest download | Simulation lab button | `apps/web/e2e/ops.test.cjs` | tested locally |
| Property tests, question-content tests, scan-aware source completeness, benchmark percentiles | generated policy inputs never allow an out-of-bounds change; no rival request returns a first-tenant id; CQ7–13 content; unfinished scans block a decision; P50/P95, cold/warm, historical reads, memory, hardware in the benchmark report | `tests/integration/test_policy_properties.py`, `test_question_answers.py`, `test_governance.py::test_unfinished_scan_of_an_evidence_source`, `experiments/benchmarks/report.md` | tested locally |
| Desired versus observed (drift) | `GET /v1/drift`, Quality page panel; drift / planned-change / in-sync / not-comparable | `tests/e2e/test_api_audit_and_conflicts.py`, `apps/web/e2e/walkthrough.test.cjs` | tested locally (two fields only) |
| Shortest supporting path | `GET /v1/graph/path`, path finder on the dependency map | `tests/e2e/test_api_graph.py`, `apps/web/e2e/walkthrough.test.cjs` | tested locally |
| Conflict decisions in the web client | form on the Quality page (operators) | `apps/web/e2e/conflicts.test.cjs` | tested locally |
| Machine-readable contracts | JSON Schemas for ingested records, system records and the change feed; OpenAPI document; ownership and delivery guarantees in `docs/contracts.md` | `tests/contract/test_schemas.py` (every stored event and feed row validates) | tested locally |
| Prediction residuals; network-dynamics export with units and workload trace | residual summary per seed for forecasting controllers; export carries units, edge strengths and a de-identified trace | `tests/integration/test_benchmark.py`, `tests/contract/test_integrations.py`, `scripts/unde-crosscheck.sh` (opt-in, passed 2026-12-22 on a copy of the sibling checkout) | tested locally |
| Ontology browser: constraints, query examples, version changes | `/v1/ontology/terms` and `/modules` extended; browser page shows them | `tests/semantic/test_vocabulary.py`, `tests/e2e/test_api_graph.py`, `apps/web/e2e/ontology.test.cjs` | tested locally |
| Model validation status | `model_validation` in `GET /v1/quality`; panel on the Quality page | `tests/e2e/test_api_graph.py`, `apps/web/e2e/walkthrough.test.cjs` | tested locally (synthetic history) |
| Controller comparison over time; identical demand per seed (model twin-1.1.0) | benchmark `timelines` and `refusals`; shared-axis panels in the simulation laboratory; separate arrival stream; replay reports the manifest's model version | `tests/integration/test_benchmark.py`, `apps/web/e2e/ops.test.cjs` | tested locally (synthetic) |
| Twin studio: demand scale and unsaved-changes indicator | `workload.rate_scale` override; unsaved state, leave warning and discard in the fork form | `tests/integration/test_scenarios.py`, `apps/web/e2e/ops.test.cjs` | tested locally |
| Source timestamp precision | `observed_at_source` in the stored envelope (server-derived, outside the content hash) | `tests/integration/test_ingestion.py`, `tests/contract/test_schemas.py` | tested locally |
| AWS service packs (identity, monitoring, keys, DNS, analytics, AI); `u:AlertRule`, `u:EncryptionKey` | six packs under `ontology/mappings/`, synthetic recordings under `fixtures/raw/aws/` | `tests/integration/test_ingestion.py` | fixture-tested |
| Google Cloud, Azure and OCI service packs | six `gcp-*`, five `azure-*` and five `oci-*` packs under `ontology/mappings/`, one synthetic recording each; no Azure key pack and no OCI DNS pack (no such type on the documented lists) | fixture-tested (`tests/integration/test_ingestion.py`); never run against a real response |
| Web client visual redesign (2026-12-23) | grouped left sidebar with icons instead of a wrapped tab row, compact top bar with a section/page crumb, new type scale, cards, tables, buttons and coloured verdict; same routes, labels and behaviour (`apps/web/src/App.tsx`, `styles.css`) | tested locally: 14 browser tests at desktop and phone width, including keyboard focus; screenshots regenerated. No user testing; a dark theme followed on 2026-12-27 (next row) |
| Web client dark theme (2026-12-27) | same design tokens with dark values; follows the system setting on a first visit, a top-bar button switches it and the choice is remembered in the browser; the graph canvas is redrawn with the theme's ink; input borders darkened in the light theme to reach 3:1 | tested locally (`apps/web/e2e/theme.test.cjs`: text contrast of at least 4.5:1 measured on four pages in dark and one in light, manual switch, reload, narrow width). Not reviewed by a person; charts were looked at only in screenshots |
| Simulator failover, write quorum, dependency states (twin-1.2.0) | interventions `database_failover`, `database_member_down/up`; `dependencies` section of a run; panel in the simulation laboratory | `tests/unit/test_twin.py`, `apps/web/e2e/ops.test.cjs` | tested locally (synthetic) |
| Simulator request mix (twin-1.3.0) | `workload.read_only_fraction`: reads skip the booking write and the confirmation; conservation holds for both classes | tested locally (`tests/unit/test_twin.py`); synthetic assumption, uncalibrated |
| Experiment bundles and reviewed equation proposals | `packages/aci/integrations/discovery.py`, migration 0006, four routes | `tests/contract/test_discovery.py` | implemented but unverified (no counterpart tool present) |
| Sector package `ucio-sector-0.1.0` | `ontology/sectors/`, `packages/aci/integrations/sector.py`, generated manifest | `tests/semantic/test_sector.py` | fixture-tested |
| Keyboard-only use | focus management in drawers, skip link, focus indicators | `apps/web/e2e/keyboard.test.cjs` | tested locally |
