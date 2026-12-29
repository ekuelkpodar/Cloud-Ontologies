# Claude Code Implementation Prompt: Enterprise Autonomous Cloud Intelligence

**Target repository:** https://github.com/ekuelkpodar/Cloud-Ontologies  
**Objective:** Extend the existing Universal Cloud Infrastructure Ontology (UCIO) and Autonomous Cloud Intelligence (ACI) reference application into a defensible, enterprise-ready multi-cloud intelligence platform. Build on the existing implementation; do not replace it with a new demo.

## 0. Role and operating instructions

Act as a principal cloud architect, knowledge graph engineer, distributed systems engineer, applied network scientist, digital twin researcher, security engineer, SRE and full-stack engineer. Take ownership of design, implementation, testing, documentation and reproducibility.

Implement all 15 workstreams in this specification in dependency order. Work incrementally and keep the repository runnable. Do not stop at design documents, pseudocode, empty adapters or UI mockups. If a requirement cannot be completed without credentials, a sanctioned environment, a proprietary dependency or independent measurement data, implement the safe testable portion, identify the exact blocker and document the evidence required to close it. Never manufacture a successful live integration, benchmark, security certification or calibrated model.

### Initial repository inspection

1. Read `CLAUDE.md`, any `AGENTS.md`, README, Makefile, pyproject.toml, lock files, CI workflows, architecture, implementation-status ledger, limitations, threat model, API and contract docs, ontology modules and shapes, mapping coverage, benchmark report and tests.
2. Inspect the latest checked-out branch, current working tree, commit history and test baseline. Preserve existing user changes. Do not assume that remembered counts or paths are still current.
3. Inventory each implemented feature, connector, schema, security control, API, UI view and integration. Trace actual execution paths rather than accepting documentation claims.
4. Run the existing offline validation, tests and demo where dependencies permit. Record actual commands, commit SHA, versions, duration, pass/fail/skip and failure reasons.
5. Create or update `docs/enterprise/implementation-plan.md`, `docs/enterprise/requirements-matrix.md` and `docs/enterprise/status.md`. Map each numbered workstream below to milestones, modules, ADRs, tests, evidence and remaining blockers.
6. Confirm the authoritative ontology and generated contracts. Modify authoritative sources and regenerate derived schemas and documentation; do not hand-edit generated outputs.
7. Research official, versioned provider and standards documentation before implementing integrations. Record sources, versions, validation dates and known caveats in `docs/sources.md`. Verify licenses before adding external packages or datasets.

### Known starting point to verify

The repository was observed to contain UCIO and ACI, 30 ontology modules (20 core-depth and 10 extension-depth in the reviewed documentation), mapping packs across AWS, Azure, Google Cloud, OCI and Kubernetes, tenant-scoped bitemporal assertions, graph projections, a synthetic freight-booking digital twin, fixed/reactive/forecast/MPC decision controllers, local and OPA policy evaluation, a simulated replica executor, deterministic typed agent capabilities, FastAPI, React/Cytoscape, and offline sibling-repository adapters.

Relevant locations include:

- `ontology/core/`, `ontology/modules/`, `ontology/shapes/`, `ontology/mappings/`, `ontology/queries/`: canonical vocabulary and validations.
- `packages/ucio/`: semantic toolkit, identity, reasoning, validation and generation.
- `packages/contracts/`: generated contracts.
- `packages/aci/store/`, `ingestion/`, `connectors/`: evidence, collection and history.
- `packages/aci/graph/`: graph views, inference and projections.
- `packages/aci/twin/`: scenarios, DES, fluid model, forecasts, experiments, controllers and plan comparison.
- `packages/aci/governance/`, `policies/`: policy, proposals, approval, simulation, audit and compensation.
- `packages/aci/agent/`, `api/`, `cli/`, `integrations/`: typed capabilities and interfaces.
- `apps/web/`, `deploy/`, `experiments/`, `fixtures/`, `tests/`, `docs/`.

The documented baseline is offline and synthetic. The original demo must remain fully functional with no credentials, network access or external AI model. Existing fixture tests are not proof of live coverage.

## 1. Target architecture and non-negotiable invariants

Develop a modular control plane with explicit boundaries:

```mermaid
flowchart TD
  A[Authorized multi-cloud collectors] --> E[Durable ingestion and normalization]
  B[Metrics logs traces events] --> E
  E --> H[Authoritative bitemporal assertion store]
  O[UCIO ontology and generated contracts] --> E
  H --> G[Versioned graph projections]
  H --> T[Telemetry and time-series read models]
  G --> I[Structural spectral topology and security intelligence]
  T --> I
  G --> D[Calibrated digital twin]
  T --> D
  I --> F[Forecasts incident detection and risk models]
  D --> C[Cascade simulation and constrained optimization]
  F --> C
  C --> P[Typed proposed plan with evidence and uncertainty]
  P --> Q[Policy approval preflight and admission]
  Q --> X[Isolated governed execution adapters]
  X --> V[Independent verification compensation or safe halt]
  V --> H
  Q --> U[Append-only governance audit]
```

Implement clear separation of observed, declared, inferred, derived, forecast, simulated, recommended, authorized and executed states. Outcomes from real execution may enter the observed plane only via verified ingestion/reconciliation, never by overwriting history or asserting a simulation is fact.

Preserve:

- Opaque resource identity based on tenant, provider, partition, scope, native type and native ID; do not use names, IP addresses or tags as identity keys.
- Tenant-scoped storage, queries, cache keys, event subjects, graph traversals, agents, jobs, reports, audit and exports. No cross-tenant data inference through counts, errors or timing under supported threat models.
- Valid time and recorded/knowledge time, stable snapshot IDs, correction history, provenance, freshness, data coverage, derivation version and retraction.
- Source assertion store as authoritative; projections must be disposable and verifiably rebuildable.
- Deterministic replay and reproducible simulation/model versions.
- API/CLI/UI compatibility, migration strategy and versioned contracts.
- Offline-first operation, dependency injection, least privilege and fail-closed policy.
- No secrets, customer payloads, credentials or sensitive telemetry exported to external models or services by default.

**Asymmetric autonomy:** Allow wide freedom to inspect, reason, experiment on isolated copies and propose improvements. Increase restrictions with action risk, irreversibility, uncertainty, blast radius, interdependency and regulatory sensitivity.

Default to observe/advise. Retain simulated mode. Introduce supervised lab execution only with explicit opt-in, authorized isolated resources, limited capabilities, budgets and approval. Production execution is disabled by default and requires a separate deployment readiness gate, authorization from the actual operator, verified identity, explicit allowlists, independently reviewed policies, proven adapter contracts and action-specific approval. Do not automatically enable production or expand privileges as part of this implementation. Even fully tested code is not permission to use it on real systems.

## 2. Fifteen engineering workstreams

### W01 — Live multi-cloud infrastructure discovery

Implement read-only connectors behind the existing collection abstraction. Maintain RecordedTransport and provide dependency-injected live transports with provider-specific pagination, bounded retry/backoff, quotas and timeout behavior.

- AWS: inventory from authorized accounts/regions, starting with existing AWS Config mappings; use documented service-specific read APIs where inventory is incomplete.
- Azure: subscription/resource inventory via Azure Resource Graph and authorized resource reads.
- Google Cloud: Cloud Asset Inventory and scoped service APIs.
- OCI: resource search and scoped service APIs; explicitly validate previously provisional kinds and field paths.
- Kubernetes: discovery, list/watch, namespace restrictions, resourceVersion/checkpoint handling and owner references. Do not read Secret contents.
- Expand native mapping coverage by prioritized families: compute, storage, networks, load balancing, databases, IAM metadata, observability, encryption key metadata, DNS, queues, containers, serverless, AI/ML resources and cost metadata. Maintain an explicit coverage matrix by provider, kind, property and evidence quality.
- Use short-lived workload identity and official SDK credential chains; separate read-only connector principals from executor principals. Never persist raw credentials or request broad administrative privileges.
- Implement incremental scans, full reconciliation, source health, checkpointing, partial-scan handling, idempotency, resource retirement, schema drift detection and quarantine. Deletion requires positive evidence or a complete authoritative scan; do not infer deletion from access denial or partial failure.
- Add configuration schemas, setup and least-privilege guidance, mocked SDK tests, known-good redacted payload fixtures and an opt-in live verification command.

**Acceptance:** Offline contract tests cover pagination, throttling, denial, retry, duplicate events and partial scan. Provider-specific verification reports distinguish fixture, emulator and real-authorized results. Live scans cannot run without explicit configuration and operator permission. No credentials appear in logs or exports.

### W02 — Continuous real-time telemetry ingestion

Create a durable, bounded ingestion pipeline for metrics, logs, traces, cloud resource events, deployment events, billing events and security findings.

- Support OpenTelemetry/OTLP-compatible inputs and documented cloud event sources as incremental adapters. Use an event envelope with tenant, source, event ID, schema version, entity reference, provenance, event/observed/received times, sequence where available and payload classification.
- Provide an in-process/offline transport and a production-capable durable bus adapter. Evaluate Kafka, NATS JetStream or equivalent; choose one primary durable implementation using an ADR rather than requiring several brokers.
- Define acknowledgment and replay semantics; use an idempotency key, durable checkpoint, outbox/inbox, bounded queues, dead-letter quarantine, late-arrival handling, backpressure, retention and replay controls. Do not promise exactly-once behavior without qualification.
- Design resource correlation with conservative identity resolution: verified links, unresolved candidates, conflict review and confidence; no cross-tenant correlation.
- Keep high-volume telemetry out of the RDF assertion history when inappropriate; store raw or aggregated series in a dedicated time-series read model with references back to source evidence.
- Introduce observability of ingestion lag, queue depth, failed mappings, coverage, event age, rate limits, dropped telemetry and recovery. Avoid harvesting secrets or retaining payload bodies unnecessarily. Apply configurable redaction, sampling and cardinality limits.

**Acceptance:** Replay and restart tests demonstrate no silent loss of acknowledged valid events under the documented durability model, no duplicate materialized assertions, bounded memory and correct out-of-order timing. Load tests report throughput, lag distribution and recovery on declared hardware.

### W03 — Production authentication and authorization

Replace fixed demo bearer tokens for non-demo deployments. Keep demo authentication isolated and refuse insecure production configuration.

- Use standards-based OIDC/OAuth2 for user and service identities; support a configured identity provider and verify JWT issuer, audience, algorithm, signature, expiry, key rotation and necessary claims. No custom cryptography.
- Derive tenant and subject from verified context, not request bodies or arbitrary headers. Add tenant membership, scoped service principals, RBAC plus ABAC, least privilege, short-lived sessions and administrative segregation.
- Define granular privileges for read inventory, read sensitive findings, manage connectors, run scenarios, propose, approve, dispatch, verify, audit, manage policy and activate emergency stop. Enforce separation of duties and prohibit self-approval.
- Authorize every HTTP route, CLI operation, async job, graph query, export, agent capability and worker event. Authenticate service-to-service calls; evaluate mTLS/workload identity as appropriate.
- Secure cookie/browser flows and address CSRF, CORS, session expiry, token storage, rate limiting and sensitive-data redaction. Add defense-in-depth on storage and query paths (including PostgreSQL row policies where useful); do not rely solely on UI checks.

**Acceptance:** Positive/negative permission matrix, expired/wrong-audience/wrong-issuer token tests, revoked/rotated identity cases, tenant-isolation tests across all stores and interfaces, confused-deputy checks and proof that malformed credentials or unavailable policy deny access.

### W04 — Digital twin calibration with infrastructure measurements

Generalize the existing freight DES/fluid model into a modular graph-derived workload twin. Separate model structure, estimated parameters, observations, synthetic fixtures and scenarios.

- Build model schemas for arrival processes, service-time distributions, queues, parallel capacity, concurrency, resource consumption, dependency latency, readiness, retry/backoff, failure domains, degraded states, recovery and cost.
- Support importing sanitized time series from opt-in authorized telemetry or user-provided measured datasets; track units, missingness, observation interval, collection bias, version, source and workload regime.
- Estimate service rates/distributions, resource/capacity relationships, failure/recovery parameters, delays and uncertainty. Compare suitable methods (e.g., empirical distributions, likelihood-based fitting or constrained optimization) before selecting.
- Split calibration from validation and final held-out testing by time/regime. Include demand shifts, unseen bursts, heavy tails and failures; use predictive intervals and sensitivity/identifiability analysis. Do not leak held-out data into calibration.
- Track a model registry with calibration runs, parameter confidence, data provenance, validation metrics, drift status, validity envelope and versions. Enable independent simulation replay and explicit states: uncalibrated, calibrated, validated, degraded or unsupported.
- Calibration is not permission to conduct load tests against production. Run fault and load experiments only in authorized isolated environments.

**Acceptance:** Deterministic calibration on generated ground truth; report real held-out error when measured data exists (P50/P95/P99 latency, throughput, backlog, resource utilization, recovery and interval coverage). Aim for P95 relative error ≤20% on suitable held-out loads, not a promise. Insufficient data or failed validation blocks high-risk recommendations. No fictional measurements are labeled real.

### W05 — Enterprise-scale graph processing

Preserve bitemporal source-of-truth semantics and extend the existing graph projection architecture.

- Implement storage interfaces with SQLite local development, PostgreSQL reference production store and a maintained graph projection such as Neo4j. Use a separate analytical projection only if justified by benchmarks. Do not require graph DB services for the offline demo.
- Support incremental outbox/CDC projection, checkpoint recovery, backfill, deletion/tombstone reconciliation, digest parity, snapshot consistency, index strategy, query budgets and predictable latency.
- Represent directed, typed, weighted, temporal and multilayer graphs. Keep dependency semantics and evidence confidence explicit. Support resource, business-service, IAM, connectivity, observability, financial, organizational and failure-domain layers.
- Provide bounded neighborhood, shortest-path, upstream/downstream, reachability, redundancy, community, bottleneck, failure-domain and time-sliced queries. Expose limits, pagination, timeout and cancellation. Enforce tenant scope server-side.
- Use offline NetworkX for small graphs; evaluate scalable graph engines or vectorized sparse representations for large jobs via benchmarks. Avoid whole-graph recomputation on each request and avoid dense matrices for large graphs.
- Add durable async graph jobs, partition-aware projections, caching keyed by tenant/snapshot/algorithm version and incremental metric computation where correct.

**Acceptance:** Rebuild parity, updates and lag detection, historical equivalence, tenant isolation, snapshot-stable analytics and benchmark tiers of 10k, 100k and 1M nodes where infrastructure permits. Include edge density, memory, p50/p95/p99 latency, exact/approximate behavior and unsupported queries; smaller successful runs must not be reported as a 1M-node result.

### W06 — Structural anomaly detection

Create a `StructuralAnomalyEngine` for authorized cloud graphs. Detect anomalous changes in structure rather than merely high CPU or failed requests.

Cover at minimum: unexpected edges, new/vanishing dependencies, degree shifts, centrality shifts, community formation/fragmentation, rare motifs, symmetry/orbit changes, spectral drift, redundancy loss, bottlenecks, dependency concentration, unexpected privilege relationships, cyclic dependencies, topology churn, temporal changes, layer mismatch, shared failure-domain concentration and unexpected service ownership changes.

- Establish per-tenant and per-resource-class baselines across comparable time windows. Account for expected deployments, autoscaling, maintenance, missing coverage and seasonality.
- Implement transparent baseline detectors first (graph edit/edge deltas, robust statistics, EWMA/change-point, motif counts, centrality/community deltas). Add learned detector plugins only when independently evaluated; a lower score is not proof of safety.
- Output finding ID, tenant, affected graph/version, metric, baseline/current value, magnitude, severity, confidence, evidence links, coverage, uncertainty, likely benign alternatives, analyst feedback and recommended investigation. Distinguish correlation from root cause.
- Add deduplication, alert grouping, suppression with expiry, triage lifecycle, human feedback and explainability. Connect findings to W09/W10 as inputs, never direct mutation authorizations.

**Acceptance:** Labeled synthetic structural changes, normal churn and missing-data adversarial cases; per-detector precision, recall, F1, false positives per asset-day and detection delay. Evaluate with held-out scenarios and report failure cases. Demonstrate that a normal scaling event need not be misclassified as an incident.

### W07 — Spectral, symmetry and topology-based intelligence

Add a modular mathematical analytics library that works with W05 snapshots and W06 detection.

- Spectral: adjacency and Laplacian operators, normalized Laplacian, connected components, spectral gap, eigenspectrum drift, spectral embeddings, graph signal smoothness/frequency and spectral clustering.
- Directed/weighted graphs: explicitly document chosen operators (e.g., symmetrized view or justified directed operator), sign and weight meanings; never silently discard direction or conflate a cost with a capacity.
- Symmetry: exact automorphism/orbit analysis only for tractable graphs, typed color/attribute constraints, equitable partitions and approximate structural equivalence via refinement/embeddings; label approximation carefully.
- Computational topology: components, cycle structure, bridges and articulation points where applicable; optional persistent homology on a meaningful filtration with an explicit metric. Do not present topological summaries as ground truth about operational risk.
- Cross-layer comparisons and graph signal processing for utilization, latency, incidents and dependency strength. Track algorithm version, runtime, numerical tolerance, uncertainty, approximation error and parameter choices.
- Use sparse solvers, budgeted iteration, reproducible seeds, small exact reference problems and caching. Gate expensive calculations by size and workload. Explain operational meaning with concrete affected resources and supporting facts.

**Acceptance:** Analytical invariants on known graphs (paths, cycles, cliques, disconnected graphs, typed symmetric graphs), NumPy/SciPy reference checks, eigenvalue tolerance tests, stability against harmless relabeling, and known structural-break detection. Report runtime/memory and approximation caveats.

### W08 — Cascading failure simulation across services

Generalize the digital twin to a multilayer network dynamics engine for forecasting failure propagation and systemic risk.

- Extend ontology semantics for hard/soft/conditional dependencies, redundancy groups, failover, health, capacity, shared failure domains, contractual dependencies, queue/backpressure, recovery and correlated hazards.
- Support multiple mechanisms: reachability failures, threshold models, queue-overload propagation, probabilistic cascade, shared failure-domain shocks and recovery policies. Implement explicit mechanism selection rather than applying epidemic models indiscriminately to all cloud failures.
- Simulate loss of required services, degraded database/cache/queue capacity, regional disturbance, resource exhaustion and changes to fallback paths using only isolated synthetic or authorized scenario state. Represent partial degradation, redundancy, delayed propagation, repair and service objectives.
- Compute impacted services, dependency paths, time-to-degradation, criticality, expected/quantile blast radius, service loss, recovery distribution, uncertainty and potential mitigations. Use Monte Carlo with matched seeds; separate conditional scenario results from predictions about actual outages.
- Add intervention comparisons (e.g., strengthen redundancy, defer workload, restore capacity) and explain assumptions. Keep inferred dependencies reviewed or scenario-qualified before they become hard constraints.

**Acceptance:** Golden networks with deterministic hand-computable cascades, redundant and conditional paths, stochastic seed reproduction, correlated failure tests and conservation/bound checks. Validate one multi-service workload in an isolated lab if explicitly authorized. No production fault injection.

### W09 — Multi-resource and multi-objective optimization

Extend the current bounded one-deployment plan enumeration into a constrained planner over heterogeneous resources and time horizons.

- Model compute replicas/instances, CPU/memory requests and limits, database and cache capacity, messaging throughput, traffic placement, storage tiers, safe schedules and verified failover/redundancy options as typed decision variables with action-dependent feasibility.
- Optimize SLOs/SLA risk, latency/throughput, availability, cost, resilience, utilization, security exposure, carbon where trustworthy data exists, operational churn and uncertainty. Keep reliability/security/approval limits as hard constraints rather than tradable weighted preferences.
- Begin with reproducible bounded candidate search; compare suitable LP/MILP, constraint programming, robust/stochastic optimization and receding-horizon methods against baseline. Justify solver selection, licensing and algorithmic limits. Permit approximation only with reported gap or clear caveat.
- Evaluate candidates under W04/W08 scenarios with no-op, reactive and fixed-capacity baselines, uncertainty intervals, Pareto frontier, feasibility reasons, action dependencies and step-wise plans. Use bounded horizon, compute budget, resource quotas, cost ceiling and cooldown.
- If evidence is stale, policy rejects, uncertainty is too high, or no plan is feasible, produce a structured abstention/escalation. Never relax hard constraints to obtain a result.

**Acceptance:** Hand-solvable constrained cases; no feasible plan, conflicting objectives, quota/budget, coupled bottlenecks and solver timeout tests; reproducible multi-seed comparisons; real-data savings are claimed only with measured evidence. Provide a decision record with objective units, assumptions, rejected alternatives and policy-relevant constraints.

### W10 — Autonomous incident remediation beyond scaling

Build an incident-to-proposal orchestrator with an evidence-based lifecycle: detect → correlate → triage → investigate → propose → simulate → approve → preflight → dispatch → independently verify → close, compensate or halt.

- Correlate W02 alerts, W06/W07 structural findings, W08 risk, W11 posture findings, change history and service objectives. Rank hypotheses with evidence; explicitly represent uncertainty and request review when attribution is ambiguous.
- Implement a versioned, typed runbook catalog with risk class, prerequisites, allowed actions/targets, required evidence, approval class, blast-radius/cost limits, verification probes, rollback/compensation and owner.
- Support simulation of low-risk bounded recovery options beyond replicas: restarting a known stateless lab workload, restoring a known-good tested configuration, reverting a canary, rebalancing an authorized test queue, or adjusting resources inside pre-approved bounds. Add scalable routing to human responders for high-risk cases.
- Production identity changes, broad isolation, destructive resource modifications, data deletion, secret access/rotation, disabling protection, and irreversible changes must not be automated by default. Treat them as review/escalation, not generic executable runbooks.
- Require independent verification, runbook version pinning, deduplication, idempotency, competing-controller detection, maximum attempt rate, circuit breakers, cooldown, cancellation and human halt.
- Agents may call only typed capabilities, not arbitrary shell, provider API, SQL, graph queries or code execution. Retrieved logs and names are untrusted data; model text cannot authorize action.

**Acceptance:** Replay incidents from fixtures; correct proposals and abstentions; approval, timeout, concurrent mutation, failed verification, failed compensation and restart tests. Demonstrate end-to-end simulation and authorized lab-only smoke tests when available, with no unauthorized mutation.

### W11 — Comprehensive cloud security posture management (CSPM)

Build a defensive posture intelligence service within the ontology, reusing provenance and tenant boundaries.

- Expand ontology classes for identity/principal, policy, permission, role binding, network reachability, exposure, configuration control, finding, evidence, exception, vulnerability record, workload artifact, security asset owner, control applicability and remediation plan.
- Implement rule packs for authorized assets across the four providers and Kubernetes: public exposure, overly broad access, encryption/key configuration, missing audit coverage, logging, backup/restore evidence, risky network configuration, change drift, deprecated resources, known vulnerability evidence and ownership gaps.
- Determine applicability before evaluating rules. Return pass, fail, unknown, not applicable or stale; missing data does not mean compliant. Support remediation priority by severity, exposure, asset importance, confidence and business impact without inventing certainty.
- Import approved findings from native cloud posture/security services and user-authorized vulnerability/image/SBOM data via normalized adapters; deduplicate and preserve provenance. Do not actively scan unauthorized endpoints or test exploitation.
- Provide policy-as-code, versioned control mappings, exceptions with owners/justification/expiry, evidence retention, review queue, compliance summaries and suggested remediations. Map to selected CIS, NIST, ISO and other applicable controls only after verifying current authoritative text and licensing. Do not claim compliance certification.
- Offer graph-based blast-radius and privilege relationship analysis for defensive triage; avoid operational exploitation paths. Connect W10 proposals to the same gate, never a bypass.

**Acceptance:** Positive/negative/stale/unknown/not-applicable cases; provider policy parity on independently labeled fixtures; no secret collection; rules produce explainable evidence and safe recommendations. Include security posture dashboard and exports with role restrictions.

### W12 — Production integration with the wider project ecosystem

Inspect each sibling repository at a pinned commit before implementing a contract. If inaccessible or not licensed for reuse, provide documented interface contracts and mocks but do not fabricate compatibility. Do not modify other repositories or fetch credentials without separate authorization.

- **AEGIS-T2A** (https://github.com/ekuelkpodar/AEGIS-T2A): align intent, risk classification, policy decision, plan digest, state version, tenant, approval and audit IDs. Existing adapter was proposal-only/offline; never mistake a generic ALLOW for a plan-bound authorization. Require decision expiry, step authorization, signature/integrity verification where supported and explicit rejection of unsupported scopes.
- **Autonomous-Cyber-Defense** (https://github.com/ekuelkpodar/Autonomous-Cyber-Defense): ingest defensive observations/findings and share minimized opaque resource/dependency references through a versioned, tenant-scoped interface. Ensure data provenance, deduplication, redaction, policy boundaries, and separate ownership of detection and remediation.
- **Network Dynamics Engine:** inspect actual package and license before implementing graph snapshot export, simulation job request, result validation and evidence import. Preserve reproducibility, graph direction, weights, units and uncertainty. Keep internal fallback for missing dependency.
- **Complexity Atlas / equation discovery:** export reviewed de-identified experiments and parameterized models; require an independent review/validation step before equations enter calibrated models.
- **Critical Infrastructure Intelligence / Regulatory Intelligence KG:** provide optional semantic sector and control crosswalks, typed scope and confidentiality classes; do not export detailed infrastructure topology across tenants or sectors without authorized purpose and governance.

Provide OpenAPI/JSON Schema and, where justified, AsyncAPI/event contracts, service authentication, idempotency keys, correlation IDs, retries with limits, circuit breakers and version negotiation. Add mocks, consumer/provider contract tests, compatibility matrix and opt-in end-to-end tests in an authorized environment. Support degraded operation when dependencies are unavailable. Optional MCP exposure must use typed capability schemas, least privilege, explicit user context and action boundaries.

**Acceptance:** Fixture compatibility and, separately, live verified interoperability per integration. No inferred compatibility from a similar payload. Missing services, invalid signatures, replay, schema mismatch and timeout are correctly refused or degraded. Record actual counterpart commits and evidence.

### W13 — Governed cloud execution adapters

Create a separate execution plane with no ambient shared administrative credentials. Keep SimulatedExecutor as the default. Add protocol/interface implementations for authorized lab resources and cloud adapter skeletons plus concrete limited operations as appropriate.

An execution capability is a registered typed operation, not a free-form command. Every operation must define provider, native resource type, target identity, bounded parameters, authorization scope, preconditions, risk class, expected state/version, idempotency, verification and compensation semantics.

Required admission conditions before any real dispatch:

1. Verified tenant/user/service principal and action scope.
2. Mode, target allowlist, account/environment, region, rate and budget limits validated.
3. Canonical immutable plan digest includes ordered steps, parameters, target IDs, policy version, evidence/snapshot IDs, expiry and expected state versions.
4. Independent approval binds the exact digest and operation; high-risk or irreversible changes escalate, not run.
5. Current policy and preflight checks reload authoritative state, ensure evidence freshness and confirm no competing controller, kill switch or version drift. Fail closed on timeout or malformed responses.
6. Dry-run/preview, explicit diff and authorized operator confirmation where supported; never equate preview success with execution permission.
7. Use short-lived dedicated executor credentials scoped to the specific account, lab resource and allowed operation. No credential material enters model context.
8. Dispatch once under documented idempotency semantics; use version preconditions where provider APIs support them. Ambiguous responses require reconciliation, not blind retries.
9. Independently read actual state, compare intended outcome and monitor SLOs; record response evidence without secrets.
10. Compensate only if eligible, policy-authorized and safe under current state; do not overwrite a concurrent actor's changes. Otherwise halt/escalate.

Store audit events with integrity protection, immutable or append-only retention where feasible, timestamps, action IDs, every policy decision, approval identity, before/after references, retries and verification status. Avoid sensitive response bodies.

Implement limited, reversible provider operations progressively, starting with a namespace-scoped test deployment in a sanctioned lab (for example a bounded change to a known stateless deployment). Use provider-specific sandbox accounts for later operations only when explicitly authorized. No arbitrary command execution, privilege escalation, generic traffic rerouting or destructive operations. The code must not auto-enable live modes.

**Acceptance:** Mock SDK and policy tests; dry-run, unauthorized mode, stale evidence, expired approval, digest mismatch, identity mismatch, concurrency, kill switch, quota, uncertain dispatch, failed rollback and service restart tests. At most one effect for idempotent action replay within stated provider guarantees. Real lab evidence is separate, opt-in and subject to a budget. No real cloud mutations occur during normal CI or default demo.

### W14 — Independent accuracy and performance benchmarks

Establish a repeatable `benchmarks/` or existing `experiments/` benchmark suite and a public-safe benchmark manifest.

- Assemble independently labeled holdouts for inventory, resource identity, dependency edges and security findings; use redacted authorized or permissively licensed data. Keep label creation independent of mapper output and training data. Record licensing, dataset version, coverage and sampling method.
- Measure detection precision, recall, F1, false-positive rate, unknown/abstention coverage, detection delay, forecast WAPE and interval coverage, twin calibration errors, cascade outcome error, optimization cost/SLO outcomes, policy correctness and rollback eligibility.
- Benchmark ingestion latency/throughput, queue backlog/recovery, graph scale/query latency, projection lag/rebuild, API p50/p95/p99, memory/CPU/disk, worker concurrency, model runtime and cost.
- Use matched seeds, reproducible environment manifests, cold/warm measurements, varied graph densities, workload regimes and failure simulations; report confidence intervals where meaningful. Compare against simple baselines and existing committed results.
- Define a benchmark result schema: hardware, commit, dependency versions, dataset split, synthetic/lab/production classification, metric formula, denominator, unit, scope, uncertainty, configuration and pass/fail/blocked criteria.
- Proposed targets (validate with owners and report rather than assume): ≥99% inventory recall on a truly independent in-scope corpus; hard-dependency precision ≥95% and recall ≥90%; WAPE ≤15% for meaningful held-out forecasts; P95 twin relative error ≤20%; ≥15% cost improvement versus a feasible reactive baseline with no worse required service objectives where applicable. If the baseline is infeasible, compare against a feasible alternative and identify it. Zero observed unauthorized mutations and zero admitted cross-tenant leakage in the defined negative test suite are mandatory test outcomes, not absolute guarantees.
- Establish performance SLO hypotheses from business requirements and baseline results; test tiered capacity, never claim production scale from extrapolation. Mark targets not measured as NOT EVALUATED.

**Acceptance:** Commands generate machine-readable results, charts/report and reproducibility bundle. CI verifies schemas and smaller regression cases; expensive tests run as opt-in/nightly jobs. Report regressions and missing datasets honestly.

### W15 — Production reliability and security validation

Harden the deployable platform and produce a readiness assessment aligned with actual evidence.

- Introduce service configuration schemas, secret references, environment separation, dedicated nonprivileged runtime identities, deployment templates, health/readiness, graceful shutdown, bounded resources and network policies.
- Plan and test high availability, failover, backups, point-in-time recovery, restore drills, schema migration and roll-forward/rollback, queue recovery, projection rebuild, key rotation and dependency outage behavior. Define RPO/RTO/SLOs with the operator; report achieved measurements separately.
- Add end-to-end OpenTelemetry observability for API, ingestion, graph, models, incidents and policy; redact tokens, identifiers and sensitive data where required. Provide alerts and runbooks for availability, lag, policy failure, stale evidence, job failures and backup problems.
- Maintain threat model, data flow diagrams, data classification, abuse cases, authentication and authorization tests, tenant isolation, prompt-injection tests, supply-chain checks, dependency/secret scanning, SBOM, signed/attested build artifacts where feasible and reproducible pinned builds.
- Use safe security testing in authorized environments. Fuzz parsers, connectors and typed contracts; cover SSRF, injection, path traversal, excessive resource use, authorization bypass and sensitive data exposure with defensive regression tests. Never perform unsolicited testing against external systems.
- Implement chaos/fault injection only on isolated synthetic or authorized test deployments: process crash, network interruption, message duplication, database outage, projection lag, policy denial and verification failure.
- Add audit retention, backup encryption, incident response, escalation, operational runbooks, access review guidance, migration and upgrades. Independently review high-risk actions and infrastructure-as-code defaults.
- Label deployments honestly: development, fixture-tested, lab-verified, staging-verified or production-approved by authorized operators. No automated production promotion without readiness review.

**Acceptance:** Threat model and control-test traceability, CI security gates, restore and failover evidence where environment permits, error budget/SLO report, redaction checks, reproducible deployment smoke tests, all required negative tests, and a go/no-go checklist with blockers. No claims of SOC 2, ISO, HIPAA, GDPR compliance certification without a proper independent assessment.

## 3. Shared ontology, APIs and data contracts

Extend UCIO with new or enriched terms as needed, preserving existing meanings. Use versioned ontology migrations, deprecation metadata, bounded inference rules, SHACL validation, stable IRIs, generated schemas and competency queries.

Define contracts for resource observations, source coverage, telemetry references, assertion provenance, graph snapshot/diff, structural anomaly, spectral metrics, topological summary, model version/calibration, cascade scenario/result, optimization problem/candidate, security finding/control evidence, incident, action/runbook, proposal, policy decision, approval, execution step, verification and audit record.

Every applicable object includes tenant, stable ID, version, timestamps, evidence, coverage/uncertainty and lineage. Add a schema registry and compatibility tests; do not create a second competing source of truth.

Expose versioned FastAPI endpoints and CLI commands under existing conventions. Prefer typed capability methods over raw query/execution endpoints. Provide OpenAPI with explicit request/response/error schemas, cursor pagination, async job IDs/status/cancellation, limits, auth scopes and idempotency for writes. Preserve existing `/v1` endpoints; introduce backward-compatible routes or a documented new version when breaking changes are unavoidable.

Suggested capability groups: collectors and coverage; telemetry and sync health; graph snapshots, analytics and anomaly findings; calibration and scenarios; cascade simulation and optimization; posture and incidents; proposals, approvals, execution and audit; integrations; operational readiness. Adapt exact names to repository conventions.

## 4. Web application

Extend the existing React/Cytoscape application; do not create an unrelated dashboard. Keep existing views and mobile/dark-theme support. Design accessible and usable views with clear loading, empty, error, stale and unauthorized states.

Add or extend:

1. Multi-cloud inventory, connector enrollment/status and source coverage.
2. Real-time telemetry/event health with filters, time ranges and drilldowns.
3. Temporal dependency explorer with layer/type filters, before/after diff and evidence.
4. Structural anomaly triage with affected resources, confidence, expected changes and evidence.
5. Spectral/topology analytics with metric explanations, graph overlays, snapshot comparisons and approximation caveats.
6. Digital twin calibration dashboard; measured vs modeled plots and held-out validation metrics.
7. Cascade lab: isolated scenario editor, dependency paths, failure timelines, recovery uncertainty and mitigations.
8. Multi-objective optimization studio: constraints, feasible/Pareto alternatives, costs and risk, no-op comparison and rejection reasons.
9. Security posture: control coverage, findings, evidence, exceptions and proposed remediation.
10. Incident workbench: hypotheses, runbook recommendations, simulation results, escalation and verification.
11. Governance center: explicit mode, plan diff/digest, policy, approvals, audit, action eligibility, kill switch and recovery status.
12. Integrations/readiness/benchmark dashboards: evidence and precise verified-vs-planned status.

Use real API-backed data. Never display synthetic values as live. Labels must distinguish observed evidence, inferred results, forecasts and simulations. Any control that changes external state must be permission-gated, present scope and consequences, and require the applicable backend admission workflow. An enabled UI button is not authorization.

## 5. Repository organization and infrastructure choices

Prefer extending existing modules over creating parallel systems. Proposed logical locations (adjust after inspection):

```text
packages/aci/
  connectors/       # recorded + read-only live transports
  ingestion/        # durable event ingestion, checkpointing
  telemetry/        # time series and event adapters
  auth/             # verified identity and policy context (or extend api/auth)
  graph/            # projections, scalable algorithms, snapshots
  intelligence/     # anomalies, spectral, symmetry, topology
  twin/             # calibration, model registry, cascade, planning
  security/         # defensive CSPM and controls
  incidents/        # triage, runbooks, proposal orchestration
  governance/       # admission, approvals, audit, verification
  executors/        # isolated typed adapters (simulated default)
  integrations/     # sibling adapters and contracts
  agent/            # bounded capabilities
  api/             # typed API and background jobs
  cli/
ontology/          # authoritative semantics, shapes, queries, mapping packs
policies/          # versioned rule packs and policy tests
apps/web/
deploy/            # offline, test/lab and hardened deployment profiles
tests/             # unit, semantic, contracts, integration, e2e, security, perf
fixtures/          # synthetic / authorized redacted data, clearly labeled
experiments/       # benchmark manifest, reports and reproducible experiments
docs/enterprise/   # plan, ADRs, status, readiness, risk register
```

Select infrastructure pragmatically through ADRs. Reuse Python, FastAPI, Pydantic, RDF/SHACL, PostgreSQL, Neo4j, OPA and React/Cytoscape where appropriate. Consider sparse numerical libraries, a durable broker and time-series storage only when justified. Isolate optional dependencies; provide locked dependency groups, local development defaults and an upgrade plan. Avoid needless microservices, proprietary lock-in and introducing multiple overlapping databases or orchestrators without measured need.

Use a local/offline profile, an isolated emulator/test profile, an explicitly authorized read-only live profile, and a restricted lab execution profile. A production configuration may exist as a reviewed template but production mutations remain disabled and cannot be enabled accidentally through environment fallback.

## 6. Phased delivery and checkpoints

Execute sequentially, with independent work within each phase where it does not undermine compatibility; retain a runnable baseline between phases.

| Phase | Workstreams | Required milestone |
|---|---|---|
| M0 | Baseline / ADRs | Verified repo inventory, test results, requirements matrix, threat model update, migration path |
| M1 | W03, W01, W02 | Verified identity, tenant boundaries, scoped collectors, durable ingestion and offline parity |
| M2 | W05, W04 | Rebuildable scalable graph and model calibration pipeline, evidence provenance |
| M3 | W06, W07 | Explainable structural/mathematical detection, evaluated algorithms and graph views |
| M4 | W08, W09 | Multi-service cascades, robust multi-objective planning, hard constraints and abstentions |
| M5 | W11, W10 | Defensive security posture and incident-to-proposal lifecycle with simulation & approvals |
| M6 | W12, W13 | Versioned integrations and restricted governed execution adapters; simulation end-to-end and lab proof if authorized |
| M7 | W14, W15 | Benchmark harness, reliability/security validation, deployment/readiness artifacts and documented blockers |

W14 and W15 start at M0 and run throughout. Test authentication and governance before enabling any real connector or execution path. Feed measured evidence back into downstream milestones without replacing original historical claims.

For each milestone:
- Specify interfaces and ADRs, write tests, implement vertical slices, run appropriate tests and the original offline demo.
- Update statuses and source references, including commit SHA and paths.
- Record behavioral changes, migration compatibility, known limitations, risk assessment and next steps.
- Use small, coherent commits if repository workflow allows; do not push, deploy, open cloud resources or modify sibling repositories without explicit request/authorization.
- If interrupted, preserve a continuation document in `docs/enterprise/resume.md` with exact commands, completed work, failing tests and next task. Continue until the work is completed or a real blocker is encountered; never mark all work done solely because the specification exists.

## 7. Testing strategy and release gates

Add tests at each layer, using the repository's existing tooling:

- **Unit and property-based:** temporal identity, event idempotency, graph invariants, numerical methods, solver bounds, auth and policy rules.
- **Semantic:** ontology parses; SHACL positive and negative cases; query parity; generated schemas/code/docs synchronized; ontology evolution compatibility and evidence retraction.
- **Contract:** provider SDK mocks, event schemas, sibling adapters, API responses, execution operations, policy tags and compatibility.
- **Integration:** restart/replay, ingestion, storage, projected graph parity, calibrated scenarios, security rule evaluation, incident lifecycle, audit and recovery.
- **End-to-end:** original offline freight demo plus multi-service incident scenarios, user/admin/approver roles, browser UI, asynchronous jobs and simulated execution.
- **Negative/security:** no cross-tenant leakage, spoofed identity, denied action, stale data, policy unavailable, invalid approval/digest, competing controller, malicious strings in data, unauthorized integration and failed verification/rollback.
- **Performance/reliability:** benchmark tiers, capacity saturation, lag, recovery, backup/restore and controlled failure tests under permitted environments.
- **Opt-in live/lab:** explicit flags, authorized credentials/resources, read-only separate from execution, budgets, cleanup plan, and clear logs. Skip when unavailable. Never run real mutation suites by default.

Update Makefile/CI using conventions already present. Aim for equivalent commands for baseline lint/type checking, ontology validation, unit/contract/integration suites, offline demo, security checks, local deploy smoke test, benchmark report and optional live/lab verification. Verify exact commands and avoid unused placeholder targets. Maintain separate markers/profiles so ordinary CI requires no real cloud credentials.

Mandatory release blockers:
- Any critical authorization, tenant isolation, policy bypass or unsafe execution issue.
- Failure to reproduce the existing offline demo or unexplained regressions in required tests.
- Claiming live/calibrated/production capability without corresponding evidence.
- Projections inconsistent with the authoritative source without a visible degraded state.
- No explicit infeasible/unknown/stale behavior.
- Hidden or unreviewed real-cloud side effects, secrets in outputs, or unbounded action privileges.

## 8. End-to-end scenario demonstration

Implement a realistic but clearly synthetic multi-service scenario based on the existing freight-booking example. Extend it to include API, auth, load balancer, cache, database, queue, workers and shared failure domains across representative providers if appropriate.

1. Replay an authorized fixture inventory and telemetry stream.
2. Validate the UCIO representation and establish historical graph snapshots.
3. Introduce realistic synthetic demand variation and benign deployment changes.
4. Introduce a synthetic missing/reconfigured dependency and constrained database/cache service.
5. Detect structural drift and show why the observed change is or is not an anomaly.
6. Calculate supported spectral/topological changes with uncertainty and evidence.
7. Calibrate the twin on the synthetic training set; evaluate on held-out synthetic regimes, explicitly labeled.
8. Simulate a dependency cascade and quantify affected services, SLOs, recovery and alternatives.
9. Run multi-resource optimization and compare the no-op, simple baselines and feasible Pareto candidates.
10. Evaluate applicable security posture controls; correlate findings with incident evidence.
11. Generate a bounded proposed plan using approved runbook definitions.
12. Demonstrate a denied proposal (e.g., stale evidence or mismatch) and a correctly approved simulated proposal.
13. Verify the isolated simulated action; separately demonstrate safe compensation or halt under a conflict.
14. Show decision lineage from evidence and model/version through policy and verification; prove no modification of observed infrastructure by simulation and no tenant leakage.
15. Export reports, benchmark results and an audit record with provenance, status and limitations.

Add this scenario to a repeatable command and browser walkthrough without breaking the original demo. If providing an optional real lab demonstration, keep it a separate flow, require consent, and report actual outputs distinctly.

## 9. Required deliverables and final report

Deliver working source code and tests, not only recommendations.

- Updated UCIO ontology modules/shapes/mappings/queries and generated contracts.
- Working connectors, durable ingestion, authentication, scalable graph projections, calibration engine, anomaly and mathematical intelligence, cascade simulator, optimizer, incident orchestrator, posture rules, integrations, governed adapters and reliable deploy profiles, to the extent supported and verified.
- API/CLI/UI updates, migration scripts, reproducible fixtures, benchmark results and test suites.
- Architecture diagram, ADRs, setup guides, data contracts, updated threat model, runbooks, policy reference, connector and capability matrix, independent-label methodology, benchmark report and readiness checklist.
- Updated README and docs; distinguish offline, fixture-tested, emulator-tested, lab-verified and production-approved capability. Keep unverifiable items as blockers.
- A final requirements table with columns: workstream; implemented files; test/evidence command; actual result; maturity; residual risk; next action.
- Final report with commit/branch, baseline vs final tests, services/operations supported, genuinely measured outcomes, performance results with units/scope, known failures/skips, integration verification and deployment prerequisites.
- Commands for an operator to verify the offline system, inspect the upgrade path, configure authorized read-only collection and request gated lab validation. Do not execute those real-environment operations without authorization.

**Definition of done:** All 15 workstreams have concrete implementation and executable tests or precisely documented external blockers; the original offline demo remains reproducible; observed and simulated state remain distinct; unauthorized actions are refused; evidence is traceable; no unsupported accuracy, performance, security or production-readiness claims are made.

Begin with M0 now. Inspect the actual repository, establish the baseline and implement the highest-priority dependency-ordered slices. Follow the plan through all milestones, update the ledger continuously and preserve the safety boundaries even when a proposed shortcut would make a demo easier.
