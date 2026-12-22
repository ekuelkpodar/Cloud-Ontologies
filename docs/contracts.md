# Contracts: which representation owns what, and what the event contract guarantees

Machine-readable contracts are generated from the code that enforces them and checked in CI (`make docs` writes them,
`make ci` fails when they are stale, `tests/contract/test_schemas.py` validates stored data against them).

| File | Generated from | Describes |
|---|---|---|
| `packages/contracts/schemas/ingestion-envelope.schema.json` | the pydantic model the pipeline validates with (`aci/ingestion/envelope.py`) | one ingested record |
| `packages/contracts/schemas/system-record.schema.json` | `aci/contracts.py` | the two records the system writes to the event store itself (reconciliation, inference) |
| `packages/contracts/schemas/outbox-event.schema.json` | `aci/contracts.py` | one row of the change feed projections consume |
| `packages/contracts/openapi.json` | the running API | every route and request model (request bodies refuse unknown fields) |
| `packages/contracts/registry.json`, `ucio-terms.ts`, `ontology/contexts/*.jsonld` | the Turtle under `ontology/` (`ucio codegen`) | vocabulary terms and relations |

## Which representation is authoritative

| Concern | Authoritative | Derived from it | Hand-maintained copies that can drift |
|---|---|---|---|
| Vocabulary: classes, relations, their meaning | Turtle in `ontology/` | JSON-LD context, registry, TypeScript term unions, vocabulary page (drift fails CI) | none |
| Shape rules for exported RDF | SHACL in `ontology/shapes/` | — | none |
| Shape of an ingested record | `Envelope` (pydantic) | the JSON Schema above | the envelope example in the brief |
| Which attributes of a record may be stored | the allowlists in each mapping pack / connector | — | none; an attribute not listed is dropped |
| History (what was said, when it held, when it was known) | tables `events` and `assertions` | graph read model, RDF export, Neo4j copy, snapshots' digests | none; every copy is rebuilt and compared |
| Identity of a resource | `ucio/identity.py` (tenant + native identity → opaque id) | ids everywhere | none |
| API request shapes | pydantic models in `aci/api` | `openapi.json` | `apps/web/src/api/types.ts` |
| API response shapes | the service functions | `docs/api-examples.md` (regenerated from real calls) | `apps/web/src/api/types.ts` |
| Policy | `policies/demo-policy.yaml` (data) and `LocalPolicy` (rules) | policy input digests | `policies/replica_change.rego` (compared with the local engine by example in the OPA lane) |
| Storage schema | SQL migrations in `aci/store/migrations` | — | none |

Two honest gaps: the TypeScript types of the web client are written by hand (the browser tests catch a mismatch only
where a flow uses the field), and responses have no declared schema in the OpenAPI document.

## The event contract

**An ingested event** carries: `event_id` (unique per tenant and source), `schema_version` (`1.0.0`), `tenant_id`,
`source` and `source_scope`, `observed_at` (event time: when the source saw it), the subject (`native_kind`,
`native_id`, optional `identity`), `operation`, `attributes`, `links`, `evidence_kind`, `mapping_version`,
`correlation_id` and `causation_id`. Ingestion time is **assigned by the server** and stored as `received_at`; a
`received_at` sent by a client is ignored. `causation_id` records which event or statement led to this one in a
workflow. It is lineage, not a claim about cause and effect.

**Payload reference.** A stored event has a sequence number and a content hash. The change feed and every statement
refer to the event by that sequence number (`event_seq`), never by copying its content;
`GET /v1/assertions/{id}/evidence` returns the stored, redacted record for a statement.

**Delivery guarantees, as implemented:**

| Property | Guarantee | Where tested |
|---|---|---|
| Sending the same event again | no effect: `(tenant, source, event_id)` with the same content is counted as a duplicate | `tests/integration/test_ingestion.py` |
| Same id, different content | never applied; recorded as an event-id conflict for a person to look at | same |
| Atomicity | an event, the statements it causes and its change-feed row are written in one transaction, or none is | same |
| Order of arrival | does not matter for the result: validity comes from `observed_at`, knowledge from server time; a late event is placed where it belongs and reported as a late correction | `tests/integration/test_bitemporal.py` |
| Order per subject | statements about one subject are versioned by validity time, not by arrival; two sources that disagree produce a conflict, not an overwrite | `test_ingestion.py`, conflict tests |
| Change feed to projections | at least once, in `seq` order, from each consumer's own checkpoint; applying a row twice gives the same result, because a row names keys and the consumer re-reads the current statements | `tests/integration/test_remote_projection.py`, projection rebuild tests |
| A consumer that falls behind | is detectable (`lag`), and policy refuses a change while the graph read model is behind | `test_governance.py::test_stale_projection` |
| Tenant | every row of the feed carries its tenant; a consumer must read statements with that tenant only | `test_remote_projection.py` (no cross-tenant link) |

**What is not provided:** there is no subscription or push interface for outside consumers (no webhook, queue or
stream endpoint). The change feed is a table read by in-process projectors and by `aci projection-remote`. Events are
accepted only through `POST /v1/ingestions` for the recorded fixture packs and through the local command line; no
endpoint accepts arbitrary events from the network in this release. Exactly-once delivery is not claimed anywhere;
consumers are written to tolerate repeats.

## What each mutating request does when it is repeated or conflicts

Observed behaviour, asserted in `tests/e2e/test_api_ops.py::test_repeated_and_conflicting_mutations_behave_as_documented`
and the tests named in the last column. "Key" means the `Idempotency-Key` header.

| Request | Repeated unchanged | Conflict | Tested in |
|---|---|---|---|
| `POST /v1/ingestions` | 201 again; every event is recognised as already stored, nothing changes | an event id reused with different content is recorded as an event conflict and not applied | `tests/integration/test_ingestion.py` |
| `POST /v1/snapshots` | the same snapshot id is returned (the id is derived from name and the two times) | none: a snapshot is immutable | `tests/e2e/test_api_graph.py` |
| `POST /v1/scenarios` | the same scenario id is returned | none: a scenario is immutable; a change is a new fork | `tests/integration/test_scenarios.py` |
| `POST /v1/experiments`, `POST /v1/plans/compare` | with the same key and body, the same job | same key with a different body: 409 | `tests/e2e/test_api_ops.py` |
| `POST /v1/experiments/{id}/cancel` | 200 with the job as it is; a finished job stays finished | none | this test |
| `POST /v1/experiments/{id}/replay` | recomputes each time; nothing is stored | a digest mismatch is reported in the body, not as an error | `tests/integration/test_benchmark.py` |
| `PUT /v1/governance` | 200, settings unchanged; the change is still written to the audit log | lab modes: 409; unknown mode: 422 | `tests/e2e/test_api_ops.py` |
| `POST /v1/proposals` | with the same key and body, the same proposal | same key with a different body: 409 | this test |
| `POST /v1/proposals/{id}/review` | 409 once the proposal has left `pending_approval`; a decision is final | digest other than the plan's: 409; author or agent: 403 | this test |
| `POST /v1/proposals/{id}/execute` | with the same key, the first result with `idempotent_replay: true`; nothing is dispatched again | without a key: 422; not authorized, expired, canceled, or target changed: 409 | `tests/integration/test_governance.py` |
| `POST /v1/proposals/{id}/cancel` | 409 (`canceled` cannot become `canceled`) | terminal states cannot be canceled: 409 | this test |
| `POST /v1/proposals/{id}/resume` | 409 unless the proposal is halted | same | this test |
| `POST /v1/conflicts/{id}/decisions` | 409 until the conflict is reopened; reopening an open conflict: 409. Every decision is kept | — | this test |
| `POST /v1/simulated-environment/{uid}/inject` | **not idempotent by design**: each call changes the synthetic target again (a redeploy raises its generation each time) | outside simulated mode: 409 | `tests/integration/test_governance.py` |
| `POST /v1/integrations/equations` | the same proposal id | bundle digest that does not match: 409; not plain arithmetic: 422 | `tests/contract/test_discovery.py` |
| `POST /v1/integrations/equations/{id}/review` | 409: a review is final | the submitter reviewing their own proposal: 403 | `tests/contract/test_discovery.py` |
| `POST /v1/validation`, `/v1/forecasts`, `/v1/aliases/lookup`, `/v1/capabilities/{name}` | compute and return; nothing is stored (capability calls count against the caller's budget) | — | `tests/e2e/test_api_ops.py` |

List endpoints are bounded: `limit` has a maximum (200 for most lists, 400 nodes for a neighbourhood) and lists that can
grow return `total`, `limit` and `offset`.
