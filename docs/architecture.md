# Architecture

```mermaid
flowchart LR
  subgraph Sources["Synthetic fixtures (recorded payloads)"]
    A1[AWS Config] --- A2[Azure Resource Graph] --- A3[GCP Asset Inventory] --- A4[OCI Search]
    A5[Kubernetes] --- A6[Terraform / OTel / billing / catalog]
  end
  Sources --> C[Connectors + mapping packs<br/>ontology/mappings/*.yaml]
  C --> I[Ingestion<br/>idempotent, tenant-scoped]
  I --> S[(Event + assertion store<br/>SQLite / PostgreSQL<br/>append-only, bitemporal)]
  O[Ontology: Turtle + SHACL<br/>ontology/] -. validates / generates .-> C
  O -. contracts .-> API
  S --> P[Graph projection<br/>rebuildable, parity-checked]
  S --> V[GraphView<br/>valid time × known time]
  V --> Q[Competency questions<br/>evidence + uncertainty]
  V --> SN[Snapshots] --> SC[Scenarios<br/>copy-on-write]
  SC --> T[Twin: DES + fluid model]
  M[Metric history] --> F[Forecast baselines]
  F --> K[Controllers: fixed / reactive / forecast / MPC]
  T --> K --> PL[Plan comparison<br/>hard gates, Pareto, no-op]
  PL --> G[Governance<br/>policy → approval → preflight]
  POL[Local policy / OPA<br/>fail closed] --> G
  G --> X[Simulated executor<br/>isolated sim_targets only]
  X --> VF[Verification → success / compensation / halt]
  G --> AU[(Audit: transitions, policy inputs, approvals)]
  Q --> API[FastAPI /v1] --> WEB[Web client]
  G --> API
  API --> CLI[aci / ucio CLI]
  X -. never writes .-> S
```

## Layers

| Layer | Package | Owns |
|---|---|---|
| Vocabulary | `ontology/`, `packages/ucio` | classes, relations, shapes, identity tuple, generated contracts. Turtle is authoritative. |
| Evidence | `packages/aci/store`, `ingestion`, `connectors` | every claim as an assertion with source, evidence kind, valid interval and recorded interval. Nothing is overwritten. |
| Read models | `packages/aci/graph` | `GraphView(db, tenant, valid_at, known_at)`, inference rules, RDF slice, projection with rebuild + digest parity. |
| Twin | `packages/aci/twin` | reference workload config, simulator, scenarios, forecasts, controllers, experiments, plans. Reads snapshots, writes only scenario/experiment tables. |
| Governance | `packages/aci/governance` | proposal state machine, policy evaluation, approvals, simulated executor, verification, compensation. |
| Interfaces | `packages/aci/api`, `cli`, `agent`, `apps/web` | tenant-scoped API, CLI, typed capabilities (no model), web client. |
| Optional | `packages/aci/integrations`, `deploy/` | sibling-system adapters and unverified manifests. |

## Rules the code enforces

1. **Identity** is `(tenant, provider, partition, scope, native kind, native id)` hashed to an opaque id. Two resources with
   the same name in two tenants are different ids; display names never key anything (`tests/unit/test_identity.py`).
2. **Two clocks.** Valid time is when a fact held; recorded time is when we learned it. A late correction closes the
   recorded interval of the old claim and opens a new one, so "who owned this at 10:15, as we knew it at 10:20" stays answerable.
3. **Evidence kinds stay apart.** Declared, observed, inferred and simulated claims are never merged; inferred edges
   carry the rule and expire with their source.
4. **The store owns history; projections are disposable.** `make projection-rebuild` drops and rebuilds the read
   model and compares digests; `aci projection-remote` does the same for an optional Neo4j copy fed through the outbox.
5. **Scenario isolation.** Scenario and experiment tables reference a snapshot; the simulator has no handle to the
   observed store's write path.
6. **Fail closed.** `policy.checked` turns any missing, malformed, timed-out or unreachable policy result into a denial.
   Before each step the service reloads state and rechecks tenant, mode, kill switch, digest, expiry, approvals, expected
   version, controller ownership, evidence age, cooldown, action rate and bounds.
7. **Only simulated execution.** The executor changes rows in `sim_targets` with compare-and-set on a version.

## Request path of a governed change

`propose` (plan + digest, evidence run attached) → policy `evaluate` → `pending_approval` → independent approver signs
the digest → `authorized` → `execute`: preflight recheck → simulated apply (CAS) → verification run →
`succeeded`, or `compensating` → `compensated`, or `halted` when the rollback would overwrite a later change.
Each transition and each policy input digest is recorded. See `docs/runbooks/governed-change.md`.
