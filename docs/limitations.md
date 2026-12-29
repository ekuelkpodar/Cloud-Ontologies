# Limitations

Read this before relying on anything in the repository.

## What this is not

- **Not connected to anything real.** No cloud, cluster, tenant, sibling service or external model was contacted at any
  point. Live collectors exist only as mappers exercised on recorded synthetic payloads.
- **Not a measurement.** Every latency, failure rate, queue age, capacity and cost figure comes from a simulator with
  invented, uncalibrated parameters (`fixtures/twin/reference-workload.yaml`). The cost rate is hypothetical.
- **Not Kubernetes HPA.** The `reactive` controller is a Python approximation. No claim about real HPA savings follows.
- **Not an executor.** Only isolated synthetic rows change. Lab modes are refused; no Kubernetes or provider executor exists.
- **Not authentication.** Demo bearer tokens are fixed strings.

## Measurement targets of the brief — where they stand

| Target | Outcome |
|---|---|
| Golden fixtures match identifiers, temporal answers and policy outcomes exactly | met on the synthetic fixtures (tests) |
| ≥ 99 % inventory recall on an independent labelled corpus | **not evaluated** — no independent corpus exists. The scorer exists (`aci score-labels`, `docs/labelled-corpus.md`) and marks any result from non-independent labels as not claimable |
| Hard-dependency precision ≥ 95 % / recall ≥ 90 % on a held-out set | **not evaluated** — only the generated fixture graph exists, which cannot be its own truth set |
| Forecast WAPE ≤ 15 % | 4–6 % on the untouched test window, but the synthetic history repeats the same hourly surge, which flatters every seasonal method. Not evidence about real demand. |
| Simulated P95 relative error ≤ 20 % against held-out data | **not evaluated** — there is no real system to compare with |
| ≥ 15 % lower modelled cost than the reactive baseline with no more objective violations | forecast arm: 8.7 % fewer pod-seconds than reactive (8928 vs 9777, 5 seeds) while reactive missed the objective in 5/5 seeds. **The 15 % target is not met.** Against the feasible fixed-peak baseline the forecast arm uses 25.6 % fewer pod-seconds. |
| Zero unauthorized mutations, zero missing audit records, successful recovery for eligible rollbacks | met in the simulated tests; one rollback is deliberately halted, not recovered, when it would overwrite a later change |
| Graph/history timings at two fixture sizes | in `experiments/benchmarks/report.md`; single machine, small sizes, in-process SQLite |

## Known gaps

- Identity merges are applied in the point-in-time view and in resource detail (reversible, history untouched); alias decisions never change a view (ADR 0008); `POST /v1/aliases/lookup` returns the candidates a name referred to at a time, never a single resolved identity. The RDF slice follows the merged view; the stored projection is a raw mirror of the history and deliberately does not.
- Remote projection: a Neo4j copy of the believed assertions is kept through the outbox with its own checkpoint (`aci projection-remote`, loopback URLs only). It is checked row for row against Neo4j 5.26 in a throwaway container (`scripts/compose-smoke.sh neo4j`, also in CI). It is a mirror for graph queries: the API never reads from it, it holds no attribute values or native ids, and it is filled on demand from the command line, not continuously. An external RDF store projection is not implemented.
- PostgreSQL: the store, scenario, governance and identity-merge suites and the HTTP operations walkthrough (background experiment jobs included) pass on a local throwaway server (46 tests). Every CLI command accepts `--database-url` (or `ACI_DATABASE_URL`); ingest, a question, the read-model rebuild, a simulation with replay and the whole demonstration pass there. Commands that start from an empty store (`ingest --fresh`, `demo`) refuse a server database that already holds events and never erase one.
- The tree forecasting model is never trained on the demo data (two seasons of history; eight are required).
- The receding-horizon controller missed the objective in one of five seeds in an earlier run with a different
  seed set; it passes 5/5 in the committed report. Treat its margin as thin.
- Plan search is a grid over one deployment's replica count plus two illustrative alternatives. No multi-resource optimization.
- Only one operation (`set_replicas`) and one target type exist in governance.
- A proposal made in `advise` mode still carries `plan.mode: "simulated"` in its document (it stops at `evaluated`).
- A simulated target is created when the first proposal for it is made (it is copied from the proposal's snapshot), so fault injection has no target before then.
- The AEGIS adapter was never exchanged with a running AEGIS (`scripts/aegis-crosscheck.sh` only confirms, offline, that the sibling's own gateway policy emits the three decision words the adapter interprets, and that the adapter never dispatches on any of them); the defense export was accepted whole by the sibling's own reader function in a throwaway environment (`scripts/defense-crosscheck.sh`), but its HTTP endpoint was not run and the contract remains that repository's unconfirmed proposal; the Network Dynamics Engine is not a dependency (no licence): the opt-in
  `scripts/unde-crosscheck.sh` passed against version 0.1.0, while the default suite uses the labelled local reference.
- `deploy/compose.yaml` is checked by `scripts/compose-smoke.sh` (locally and in CI): the image builds, the API answers on loopback, and with the `postgres` profile it stores its data in the PostgreSQL container. A third mode runs the whole suite except the PostgreSQL lane inside the image with no network, a read-only root and an unprivileged user (none skipped; the OPA binary is copied from the pinned OPA image and mounted for the run, it is not part of the API image). The API in that profile uses its built-in policy engine (the OPA client accepts loopback URLs only, so the OPA container is reachable but unused). Building behind a TLS-inspecting proxy needs `ACI_BUILD_CA_BUNDLE`. The kind manifests were never applied.
- Provider documentation check (2026-12-20/21, `docs/sources.md`): 25 of 36 cloud kinds are `type-verified`; Azure site functions and all 10 OCI kinds are `provisional`. Cache clusters, blob containers and site functions are read from their own APIs because the inventory sources do not list them. Nested paths were confirmed for AWS (one error found and fixed: EKS `ClusterStatus`), Azure and Google Cloud. Kubernetes fields the mapper reads were all read in the API reference. Not confirmed: that OCI `additionalDetails` uses the resource attribute names the pack reads (Oracle documents the attributes per resource and the `return allAdditionalFields` clause, but no response example) and the casing of OCI type names. Synthetic fixtures follow the packs, so a wrong path would not fail a test; only a real payload would show it.
- Extension-depth ontology modules (10 of 30) have one meaningful class, relation, example and question each, no more.
- Web client: browser tests cover all 18 questions except CQ14, 15 and 17 at phone width; a successful `resume` and a failed
  verification with compensation have no browser coverage (the public API cannot provoke the first). The merged-record
  notice is covered by a test that records a merge in its own throwaway store, because the demo data has none and the API cannot record one. The typed capability endpoints have a view (list, arguments, a call form) with browser coverage of one successful call and two refused ones; the other eight capabilities are called only by API tests.
- Executing with the kill switch on answers HTTP 200 and permanently denies the authorized proposal; a fresh proposal and approval are needed afterwards.
- CQ15 over the API runs synchronously (about 30 s) unless `wait_seconds` is given, in which case it runs as a background job and answers 202 until done; the web client uses that form and shows the job's state and progress. Benchmark jobs count finished simulation runs; plan comparisons count finished candidates (a candidate stops at its first violation, so runs cannot be counted ahead); a single run reports none; CQ14, CQ15 and CQ17 report their snapshot times both in `time_scope` and at the top level.
- Traces: the mapper reads the peer service from `server.service.name` (OpenTelemetry semantic conventions 1.46.0) and still accepts the deprecated `service.peer.name` and `peer.service`; the recorded fixture uses `peer.service`. Spans whose peer attributes disagree are counted and not resolved.
- External alignments: the W3C and CoCoOn terms are declared in the published vocabularies and the FOCUS column identifiers appear in FOCUS 1.5 (checked 2026-12-22); allowed values and meanings were not compared. TOSCA and STIX targets are unchecked (no RDF vocabulary; the STIX namespace IRI does not resolve) and the STIX row asserts no mapping.
- See `docs/threat-model.md` for security weaknesses.
- Until this fix (2026-12-20) the packs' `null: unknown` setting was silently ignored (YAML read the key as empty), so a field that should exist but was missing was dropped instead of stored as an explicit unknown. It is honoured now and tested; no fixture had such a gap, so no recorded result changed.

## Requirements of the brief found unmet by a re-audit (2026-12-22)

A read-only pass over the whole brief compared each concrete requirement with the repository. Fixed the same day:
the stale-projection denial (the runbook claimed it; no code did it), a snapshot id in every answer, the `scope`
filter on resources, refusal of a reused ingestion idempotency key with a different body, and four stale references.
Still open, with the brief's line number. Each was reported by the audit; those marked ✔ were re-checked by hand.

| Brief | Requirement | State |
|---|---|---|
| L409 | Four-controller comparison charts with shared axes and uncertainty bands | **done 2026-12-22**: one panel per controller on the same time axis and vertical scale (P95, confirmation backlog, ready pods), with the lowest and highest seed as a band and a table of requests not served by reason. The band is the spread of the seeds, not a confidence interval; cost is in the table, not charted over time |
| L450 | Operational documents: backup and restore, tenant offboarding, retention, policy outage, failed ingestion, telemetry delays, model drift, incident response | **written 2026-12-22** (`docs/runbooks/`); backup and offboarding are new tested commands; retention and drift monitoring are documented as not implemented |
| L186 | Record resolution decisions for conflicting statements | **done 2026-12-22**: `POST /v1/conflicts/{id}/decisions` (prefer, both-valid, reopen), append-only, with a form on the Quality page for operators |
| L440 | Benchmark report: historical reads, hardware, cold versus warm, memory, P50 and P95 | **done 2026-12-22** for SQLite in memory at two sizes (`experiments/benchmarks/report.md`); PostgreSQL, concurrency and the HTTP layer are not measured |
| L356 | Audit records for refused attempts and for mode / kill-switch changes | **done 2026-12-22**: `GET /v1/governance/audit`; rows are not signed and reads are not logged |
| L284 | Simulator: failover and quorum dependencies | **done 2026-12-22 (model twin-1.2.0)**: a database failover is an outage of a configured length when a standby exists and an open outage when none does; a write quorum over members degrades first and fails only below the quorum; time in available, degraded and unavailable states is reported separately (unknown is stated as not produced by the simulator). Simplifications: fixed failover time, no replication lag, lost writes or split-brain; members do not differ. The fluid model and the plan comparison do not use these events |
| L54 | Versioned sector package linking organization, business service, sector, requirement and evidence | **done 2026-12-22 as a fixture-tested package** (`ucio-sector-0.1.0`): `ontology/sectors/` adds a Sector class and three links with shapes; the manifest `packages/contracts/sector-package.json` lists identifiers, links, files and the event contracts by digest. One synthetic freight example; no real sector's requirements are encoded, and the sector terms are not loaded into the store or the API |
| L55 | De-identified experiment bundles for USDE / Complexity Atlas, with review before accepting discovered equations | **implemented but unverified 2026-12-22**: `GET /v1/experiments/{id}/bundle` gives hypothesis, assumptions, interventions, seeds, results and residuals without tenant, identifiers or names; a proposed equation is recorded and stays `proposed` until an approver other than its submitter accepts or rejects it. Neither tool is present, so the bundle format is this system's own and was checked against nothing. An accepted equation is a record only; no model reads it. Plan comparisons are not exported |
| L53 | Defensive exchange of control assessments, remediation proposals and evidence references | **blocked by the counterpart**: the sibling repository defines one contract for this system (`cloud-ontology-resources`, resource records) and none for assessments or proposals (checked at its commit `21fe5d5`). A contract invented here alone would have no reader to verify it against |
| L51 | Network-dynamics export with units and workload trace | **done 2026-12-22**: units, per-edge strengths (disagreements kept), conditional flag and a workload trace by node index, limited to the knowledge time; the engine's own cross-check still passes. The engine has no model that consumes the trace |
| L242 | Reconcile Terraform drift against observed state | **done 2026-12-22**: `GET /v1/drift` and the Quality page compare replica count and instance class (the only desired fields the plan mapper keeps) and separate drift from a planned change; nothing is repaired |
| L406 | Dependency map: shortest supporting path | **done 2026-12-22**: `GET /v1/graph/path` and a path finder on the map; shortest by number of statements, not by strength |
| L408 | Twin studio: edit workload and redundancy, show unsaved changes | **done 2026-12-22**: demand can be scaled (`workload.rate_scale`, 0.1–3, compounding across forks); database redundancy is editable (members, write quorum, standby, failover time) and failover or member loss can be added as interventions; the form states unsaved changes, warns before the page is left and can discard them. Redundancy of components other than the database is not modelled, and workload shape (the segments) is editable through the API only |
| L404 | Ontology browser: constraints, query examples, version changes | **done 2026-12-22**: each term shows the SHACL constraints that target it (read from the shapes file), the packaged queries that use it and the release history; inherited constraints are not expanded per subclass |
| L65 | JSON Schema contract files and a statement of which representation owns each field | **done 2026-12-22**: `packages/contracts/schemas/`, `openapi.json`, `docs/contracts.md`; web client types remain hand-written and responses have no declared schema |
| L396 | Event contract: payload reference and documented delivery guarantees | **done 2026-12-22**: `docs/contracts.md`; no subscription interface for outside consumers exists |
| L212 | Separate mapping packs for identity, monitoring, keys, DNS, analytics and AI services | **done for three providers, 2026-12-23**: six AWS packs, six Google Cloud packs (`gcp-identity`, `gcp-monitoring`, `gcp-keys`, `gcp-dns`, `gcp-analytics`, `gcp-ai`) and five Azure packs (`azure-identity`, `azure-monitoring`, `azure-dns`, `azure-analytics`, `azure-ai`). All fixture-tested on synthetic recordings; type strings read on each provider's page; identity, scope and (where a verified field exists) name or location only: nothing inside `configuration`, `resource.data` or `properties` is mapped. **No Azure key pack**: the documented Resource Graph list has vaults and managed HSMs but no key type, and a vault is not a key. Five OCI packs followed on 2026-12-25 (`oci-identity`, `oci-monitoring`, `oci-keys`, `oci-analytics`, `oci-ai`), same rules. **No OCI DNS pack**: the documented Search list has no DNS type. The casing of OCI type names in a real response is still unverified (item 2 in `docs/resume.md`). None of these packs is in the demo dataset |
| L304 | Controller comparison reports prediction residuals | **done 2026-12-22**: bias, mean, P95 and worst absolute error per seed for the forecast and receding-horizon arms (`experiments/benchmarks/report.md`) |
| L446 | Property tests for policy bounds and for no cross-tenant results | **done 2026-12-22**: `tests/integration/test_policy_properties.py` (generated inputs); the Rego copy is compared by examples only |
| L238 | Retain the original precision of source timestamps | **done 2026-12-22**: storage is still UTC at microsecond precision (sortable), and each stored event now also records how the source wrote the instant (text, precision, offset, whether storage truncated it). Kept for `observed_at` only; `valid_to` and metric points are not covered |
| L411 | Model validation status on the Quality page | **done 2026-12-22**: the quality report states the twin's calibration status (uncalibrated, synthetic, never compared with a real system) and the forecasters' scores on an untouched test window against the last-value baseline. Scores are on synthetic history only |

Weaker points the audit noted: "source completeness" in governance now also requires that every source behind the
evidence finished its last scan (fixed 2026-12-22); questions 7–13 now have tests of their answer content
(`tests/integration/test_question_answers.py`). Error responses are declared since 2026-12-22: every operation names the problem document for 401, 422 and any
other error, and real errors are validated against it (the generated default had described a 422 body this API never
sends). Success responses are declared for four core read endpoints since 2026-12-23 (resource list, resource detail, graph
neighbourhood, competency-question answer; `packages/aci/api/responses.py`), written by hand and checked against real
responses across classes and two points in time. That check found one inconsistency, fixed: a resource absent at the
requested time was returned without its `family` member. Thirteen more read endpoints followed on 2026-12-25 (health, identity, clock, quality, governance, and the list
endpoints, whose rows are declared only as objects). The rest followed on 2026-12-26, so all 57 operations declare one. `tests/conftest.py` checks every successful JSON
response any test receives against its declared schema, and a test fails if a declared schema was never exercised. That
check found two gaps: `policy` in the governance answer can be null, and the `202` answer of CQ15 was missing from the
document (now declared). Five operations had no HTTP test at all and got one (`tests/e2e/test_api_remaining_ops.py`).
On 2026-12-27 list rows and the nested members the web client reads were described too (plans, policy, scenario
inputs, decision timeline, forecast). Comparing the client's types found the forecast schemas wrong for a tenant with no
demand history (they promised members that answer does not have); corrected and tested. Run results, plan comparisons and the experiment manifest followed on 2026-12-27; that comparison showed the client
assumed a modelled cost is always a number, while it is null when no price is known (client fixed). Benchmark results followed the same day, with an API test that
fetches a finished benchmark; the client assumed per-controller statistics and the price table are never null (fixed).
The client's displays for an unknown price are not reachable in this build, because a scenario cannot change the price
table, so they are untested; what the simulation returns without a price is checked against the declared schemas in a
unit test (2026-12-28). That test also found that a recommendation to keep the current replicas has no first step: the
schema and the client type now allow it, and the benchmark report no longer fails on it (the web client already
showed that case separately).

Fault injections are validated with the request since 2026-12-29. Before, a malformed one was accepted and the job then
failed as an internal error, or ran with a value the model silently clamped (a cache hit rate of 7 became 1). A replica
count outside the bounds is still accepted on purpose: the model clamps it like any scaling request and counts the clamp.
Overrides, plan weights and plan candidates are checked with the request as well: before, a wrong one was queued and its
job failed afterwards, and a malformed workload segment failed as an internal error. A probe of 676 malformed experiment
requests now gets 422 for every one the model cannot use.
The read side was probed the same way (5,220 requests with junk query values and identifiers): the only server error
was a conflict number too large for a 64-bit store, now refused with 422; list offsets are capped for the same reason.
Run against PostgreSQL, the same probes found one more: a NUL character in an identifier or a body reached the store,
which cannot hold one in text, and came back as a server error (SQLite stored it). It is refused with 422 at the API on
every store. The probes are scratch scripts, not part of the test suite; the cases they found are tests. On 2026-12-28 the answers of the seventeen numbered competency questions got a schema each, chosen by `question_id`: the top-level
members every answer in the API tests carries, with nested values left open. They are derived from those answers, not
from a reading of each question's code, so a member that is optional in data the tests never produce could be declared
required. CQ16 followed, written from its code and tested over HTTP for an executed and an advice-only decision.
The web client's types for the declared schemas are generated (`apps/web/src/api/generated.ts`, drift-checked) since
2026-12-25, and `contractCheck.ts` makes the build fail when a hand-written type reads something the API does not
declare. Its first run found one real mismatch (a resource's source scope can be null; the client assumed text) and
three places where the declared schema was looser than the code. Views still use the hand-written types. Keyboard use is now tested end to end (`apps/web/e2e/keyboard.test.cjs`, 2026-12-22): skip link, opening a
drawer with Enter, focus kept inside it in both directions, stacked drawers, focus returned to the opener, and a visible
focus indicator and an accessible name on every control of every page reachable from the navigation (as first rendered;
controls that appear only after an action are covered on the explorer page alone).

## Second re-audit (2026-12-22)

A second read of the brief against the code found these; each was checked in the code before it was changed.

| Brief | Finding | Status |
|---|---|---|
| L160 | Dependency evaluation ignored recorded readiness: a pod recorded as not ready counted as available | **fixed**: `ready: false` is unavailable, a pod with no recorded readiness is unknown, a workload with 0 ready replicas is unavailable; partly ready workloads are reported, not judged. Provider status strings ("available", "RUNNING") are still not interpreted |
| L160, L267 | A healthy dependency cycle evaluated as unknown, and the registry claimed strongly connected components that no code computed | **fixed**: a cycle's members are evaluated together (worst state reachable from any member); the registry sentence now says that. Cycle and missing-target cases are tested (`tests/integration/test_dependency_evaluation.py`) |
| L381 | Neighbourhood traversal had no direction and cut silently at the limit | **fixed**: `direction=out|in|both`, repeatable `predicate`, and a `truncated` flag shown on the map |
| L406 | The map coloured nodes by source provider, not by resource family | **fixed**: nodes carry `family` (their domain module); seven families get a colour each, further ones share grey and are named in the legend |
| L15 | Browser-test counts differed between documents; one sentence said nothing under `deploy/` was run | **fixed** |
| L190 | An inferred candidate stayed believed after its premise was retracted; and a `retract` event could not get through ingestion at all (its attributes were filtered with the wrong allow-list, so it was quarantined as invalid) | **fixed**: retraction is accepted, and inferred claims are cut back to the time their premises are still believed; earlier knowledge stays on record. Tested through the pipeline |
| L242 | Trace retention in the recording was read by nothing | **fixed**: recorded on each `calls` claim (`retention_seconds`). Nothing acts on it: no trace data is deleted by this system |
| L236 | No warning for an inventory source that has not completed a scan recently | **fixed**: `age_seconds`, `stale` per source and `stale_sources` in the quality report, shown on the Quality page. One default threshold (4 h) for all sources, because no source declares its scan interval |
| L137 | 28 of 51 registered relations had no evidence rule or temporal scope, and 38 had no example | **fixed**: every registered relation now states source and target types, evidence rule, temporal scope, inference behaviour and an example; a test requires it and parses each example |
| L246 | No test showed a packaged SPARQL query agreeing with the API's answer from the SQL read model | **fixed**: nine packaged queries (CQ1–6, 9, 12, 13) are compared with the API on the tenant's RDF projection (`tests/integration/test_sparql_parity.py`). The comparison found two defects in the RDF projection, both fixed: an explicitly unassigned service appeared as owned, and restore tests carried no date. CQ10 runs on the vocabulary, not the tenant slice |
| L194 | Licences of the aligned vocabularies were not recorded | **recorded** in `docs/sources.md` as stated on each publisher's page; two entries are marked as not read in full. The repository itself has no `LICENSE` file (owner's decision) |
| L92 | Name reuse after deletion was kept apart by identity but never reported | **fixed**: the quality report lists names that a different resource of the same kind, scope and namespace took after the first ended (`name_reuse`), shown on the Quality page. Tested through ingestion |
| L304 | A configuration without a price would crash the simulator instead of reporting an unknown cost | **fixed**: cost is `unknown` with a reason when the rate or currency is missing; capacity-seconds are still reported and no difference is computed from unknown costs. Not reachable through the API, where the price table cannot be edited |
| L275 | Request mix in the simulator | **done 2026-12-22 (model twin-1.3.0)**: `workload.read_only_fraction` sets the share of requests that only read. A read does no booking write and publishes no confirmation; on a cache hit it does not touch the database, on a miss it does. The reference value is 0, so the benchmark's controller results are unchanged. Two request classes only, and no trace sets the share: it is a synthetic assumption |
| L405 | Freshness in the resource drawer | **fixed**: the drawer lists, per source, when it last reported the resource's own state and how old that is at the knowledge time shown, with a stale mark past the default four hours. Metric freshness stays on the Quality page |
| L372 | Three lists returned every row | **fixed**: scenarios, snapshots and equation proposals take `limit`/`offset` and return `total`; the experiment list's limit is capped |
| L394 | Idempotency and conflict behaviour was not stated for every mutation | **fixed**: table in `docs/contracts.md`, each row observed and tested. Simulated-environment injection is deliberately not idempotent |

## Simulation model 1.1.0 (2026-12-22)

Until `twin-1.0.0` the simulator drew arrivals and service times from one random stream. Once two controllers made
different scaling decisions, the same seed no longer produced the same arrivals, so "matched seeds" were matched only
up to the first decision. `twin-1.1.0` gives arrivals their own stream; `tests/integration/test_benchmark.py` checks
that demand is identical for a seed under every controller. Consequences: results for a given seed differ from 1.0.0,
the benchmark report was regenerated (the finding did not change), and a manifest written by 1.0.0 does not replay to
its stored digest — replay now says which model version wrote the manifest instead of reporting a bare mismatch.
Service times, retries and cache hits still share one stream, so two controllers do not see identical service draws.
