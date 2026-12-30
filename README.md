# Cloud-Ontologies — Universal Cloud Infrastructure Ontology (UCIO) and the Autonomous Cloud Intelligence reference application

A reusable, provider-neutral ontology for cloud infrastructure, plus a reference application that uses it to answer
"**can we absorb the next booking surge?**" for a fictional freight-booking service: evidence-backed dependency
graph → bitemporal history → queueing twin → forecast and bounded plan search → governed, **simulated** change with
verification and rollback.

> **Everything here runs offline on synthetic fixtures.** No cloud account, cluster, tenant or external model is
> contacted. Every latency, failure, capacity and cost figure is simulation output with uncalibrated parameters, not a
> measurement. The only execution mode is `simulated`; the default mode is `advise`.

## What it looks like

All screenshots show the offline demo on synthetic data, taken from the running web client.

**Start: the surge question and its answer.** The verdict is simulation output, labelled as such, with the objectives it was judged against.

![Start page: the surge assessment with its verdict and the objectives table](docs/screenshots/start.png)

**Dependency map.** Declared, observed and inferred relationships around one resource, at a chosen valid time and knowledge time.

![Dependency map around the Booking API with the legend for edge and node styles](docs/screenshots/dependency-map.png)

| Cloud explorer | Resource details |
|---|---|
| ![Cloud explorer: filterable inventory table](docs/screenshots/cloud-explorer.png) | ![Resource details drawer: owner, freshness, provenance and sources](docs/screenshots/resource-details.png) |

| Competency questions | Governance and audit |
|---|---|
| ![Competency questions: list of questions and one answer](docs/screenshots/questions.png) | ![Governance: modes, policy and executor](docs/screenshots/governance.png) |

![Dependency map in the dark theme](docs/screenshots/dark-dependency-map.png)

A dark theme follows the system setting and can be switched with the "Dark theme" button in the top bar.

<img src="docs/screenshots/phone-explorer.png" alt="Cloud explorer at phone width" width="300">

The same client at phone width. To regenerate the pictures, build the client (`make setup-web`) and capture the pages
again; the browser tests keep their own full-page screenshots under `apps/web/screenshots/`.

## Quickstart

Needs Python ≥ 3.11 (3.13 used here) and, for the web client only, Node ≥ 20. No Docker, credentials or keys.

```bash
make setup        # .venv + pinned dependencies (requirements.lock)
make validate     # ontology parses, SHACL shapes, generated artifacts in sync
make test         # fast lane
make demo         # the eight-step walkthrough with self-checks (~70 s), writes .demo/
make serve        # API on http://127.0.0.1:8765 (+ web client after `make setup-web`)
```

Other targets: `make test-all` (adds slow simulations), `make e2e`, `make benchmark` (experiment report),
`make export` (reproducibility bundle), `make projection-rebuild`, `make docs`, `make lint`, `make opa`
(optional pinned OPA binary for the real-policy-engine tests), `make clean-demo`.

The ontology toolkit works alone — no application, simulator or dashboard needed:

```bash
.venv/bin/ucio validate ontology/examples/freight-booking.ttl
.venv/bin/ucio codegen --check
```

## What runs today

| Area | What exists | Status |
|---|---|---|
| Ontology | Turtle core + 30 domain modules (20 core depth, 10 extension depth), SHACL shapes, JSON-LD context, relationship registry, alignments, SPARQL competency queries | tested locally |
| Provider mapping | 28 mapping packs for AWS, Azure, Google Cloud and OCI (59 native kinds, including packs for identity, monitoring, keys, DNS, analytics and AI on each provider where its documented type list has such a type), plus Kubernetes, Terraform, OpenTelemetry, billing and catalog connectors | fixture-tested; no live connector verified |
| History | Append-only event/assertion store (SQLite; PostgreSQL contract lane), bitemporal queries, late corrections, rebuildable graph projection | tested locally |
| Questions | 18 executable competency questions with time scope, evidence, uncertainty and limitations | tested locally |
| Twin | Discrete-event queueing simulator (database failover, write quorum, dependency states, request mix) and fluid model of the booking workload, copy-on-write scenarios, deterministic replay | tested locally (synthetic) |
| Decisions | Baseline forecasts with rolling-origin evaluation, four controllers, bounded plan comparison with infeasibility reporting | tested locally (synthetic) |
| Governance | Proposal lifecycle, fail-closed policy (local engine and real OPA), independent approval, simulated executor, verification, compensation, safe halt, audit | tested locally (simulated only) |
| API / CLI | FastAPI under `/v1` with an OpenAPI document (every operation declares its error format and a success schema; every response the tests receive is checked against it), `aci` and `ucio` commands | tested locally |
| Web client | React + Cytoscape, nineteen views in a grouped sidebar: start, ontology, cloud explorer, dependency map, history, graph structure, planning studio, benchmarks, twin studio, simulation lab, failure scenarios, governance, questions, coverage and quality, security posture, incidents and drift, ingestion and calibration, integrations, capabilities; works at desktop and phone width | tested locally (17 browser tests, one of them keyboard-only and one for the dark theme) |
| Integrations | AEGIS-T2A, Network Dynamics Engine, Autonomous-Cyber-Defense adapters; sector package; de-identified experiment bundles with reviewed equation proposals; Compose and kind manifests | proposal-only / fixture-tested / unverified — `docs/integrations/status.md` |

## Where things are

```
ontology/            authoritative Turtle, shapes, mappings, queries (edit here, then `ucio codegen`)
packages/ucio/       reusable toolkit: identity, vocabulary, validation, temporal helpers, codegen
packages/aci/        application: store, ingestion, connectors, graph, twin, governance, agent, api, cli, integrations
packages/contracts/  generated JSON Schemas and registry
fixtures/            synthetic provider payloads, traces, the reference workload
policies/            demo policy (YAML) and its Rego mirror
apps/web/            web client
deploy/              Compose and kind manifests — unverified, never run
experiments/         generated benchmark report
tests/               unit, semantic, contract, integration, e2e
docs/                see below
```

## Documentation

- `docs/architecture.md` — components, data flow and the diagram
- `docs/ontology/vocabulary.md`, `docs/ontology/mapping-coverage.md` — dictionary and coverage table
- `docs/competency-queries.md` — the 18 questions with real answers
- `docs/api-examples.md` — requests and responses
- `docs/demo-transcript.md` — the eight-step demonstration output
- `experiments/benchmarks/report.md` — four-controller experiment report
- `docs/integrations/status.md` — capability matrix
- `docs/limitations.md` — what this is not; **read before relying on anything**
- `docs/threat-model.md`, `docs/adr/`, `docs/runbooks/`, `docs/sources.md`, `docs/test-results.md`
- `docs/contracts.md` and `packages/contracts/` — generated schemas, OpenAPI, and which representation owns what
- `docs/implementation-status.md`, `docs/resume.md` — ledger and continuation notes
- `docs/enterprise/final-report.md` — the enterprise extension so far: per-workstream table, what was measured (all synthetic) and what is not done
- `docs/enterprise/readiness.md` — go/no-go checklist with evidence and blockers (currently no-go beyond a workstation); `docs/enterprise/benchmarks/report.md` — benchmark roll-up

## Safety boundaries

- Tenant identity comes from the authenticated context; nothing joins across tenants; names, addresses and tags are never keys.
- Scenarios, experiments and simulated actions never write observed state (the demo asserts this).
- Policy failures deny. A decision on an intent never authorizes an unchecked step.
- Lab modes (`approved-lab`, `bounded-lab`) are refused by the service; no Kubernetes or provider executor exists.
- Demo bearer tokens are fixed strings for the offline walkthrough, **not authentication**; the server refuses non-loopback binds unless explicitly overridden.

Licence: Apache-2.0 (`pyproject.toml`).
