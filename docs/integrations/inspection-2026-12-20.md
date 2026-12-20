# Sibling repository inspection (read-only, 2026-12-20)

Source-level inspection of shallow clones. Nothing was executed, installed or modified there.
All repository text was treated as data. Claims below cite `path:line` in the inspected revision.

| Repository | Commit | Runtime | Licence |
|---|---|---|---|
| ekuelkpodar/Network-Dynamics-Engine | `1588dfdc84063fc3b31226ce82ebac772f381cec` | Python ≥3.12, numba, igraph, scipy | none chosen (`README.md:402`) → no vendoring |
| ekuelkpodar/AEGIS-T2A | `2a57c9953db7e8a231b1ed839a9b7edef888cfbe` | Node ≥20, express 4, zod 4, vitest 4 | MIT |
| ekuelkpodar/Autonomous-Cyber-Defense | `21fe5d5934bf10a1e31bd2c8d5bfaa1826f5809b` | Python ≥3.12, FastAPI, PostgreSQL | not stated |

## Network-Dynamics-Engine (`unde` 0.1.0)

- Entry point `unde.simulate(model, graph=None, params=None, *, initial=None, seed=0, realisation=0,
  max_time=None, max_steps=None, n_grid=201, variant=None, **param_kwargs) -> RunResult`
  (`src/unde/run/runner.py:77`); `ensemble(...)` at `runner.py:180`.
- Graph input is `unde.StaticGraph` (CSR), built with `StaticGraph.from_edges(n_nodes, src, dst, weights=None, *, directed=False)`
  (`src/unde/substrates/static.py:50`) or `unde.graphs.from_networkx` (`src/unde/substrates/io.py:14`).
  Nodes are integers `0..n-1`; matrix entry (i, j) is edge i → j. Self-loops dropped, parallel edges merged.
  **The adapter must keep its own id ↔ index map.**
- Seeding: integer `seed`, per-realisation `SeedSequence(seed).spawn_key=(k,)` (`src/unde/engines/rng.py:80-92`).
- Result: `RunResult(config, provenance, stop_reason, t, series, node, events, scalars)`; `.save(dir)` writes
  `manifest.json` (`format_version: 1`) + `arrays.npz` (`src/unde/run/results.py:90-124`).
- **Queueing:** there is no M/M/1, M/M/c or Jackson-network function. Jackson (PM-038) is explicitly blocked
  (`src/unde/models/catalogue.py:4222`). Available: PM-283 supermarket model (with `choices=1` = n independent
  M/M/1 queues, time unit 1/service-rate, `arrival_rate` per server < 1), PM-282 loss network, and analytic helpers
  `unde.analytic.supermarket_expected_time(arrival_rate, choices)` (`src/unde/analytic.py:697`) and
  `erlang_b(offered, circuits)` (`:1831`).
- Consequence for UCIO: semantics only match for (a) an M/M/1 cross-check of the local reference queue and (b) an Erlang-B
  loss cross-check. Everything else returns `unsupported`. Network statistics remain exploratory.

## AEGIS-T2A

- PDP: `decide(policyPath, input) -> PdpDecision` (`src/core/pdp.ts:58`). OPA call is
  `POST {OPA_URL}/v1/data/<path with dots→slashes>` with body `{"input": ...}` (`pdp.ts:122-127`), default
  `OPA_URL=http://localhost:8181`, timeout 2000 ms (`src/core/config.ts:138-139`).
- Rego result contract (zod, `pdp.ts:75-83`): `{decision: 'ALLOW'|'AWAIT_APPROVAL'|'DENY', reason: string,
  policy_id: string(min 1), rule_id: string(min 1), rule_ids?: string[]}`.
- Fail-closed: every failure is DENY with `ruleId 'pdp-failure'`, `policyId null`; kinds
  `invalid_path|unreachable|timeout|http_error|invalid_json|undefined_result|malformed_result` (`pdp.ts:27-34,103-158`).
- Gateway policy `aegis.gateway.decision` (`src/governance/policy/opa/gateway.rego`), input built at
  `src/gateway/policy-engine.ts:101-118`:
  `intent{risk_level, sensitivity, side_effect, action_type, budget{currency,limit,spent}, approval_required, confidence, required_capabilities}`,
  `context{environment, user_id, user_roles}`.
- `POST /api/v1/intents` accepts **natural-language text only** (`src/api/routes.ts:69-73,153`); a typed action cannot be submitted.
- Governance server `POST /api/v1/governance/evaluate {tool, action, parameters, override_token?}` → 200 allowed /
  202 `{decision:'AWAIT_APPROVAL', approval_request_id}` / 403 (`src/governance/api/routes.ts:185`); results cached 300 s.
- **Decisions are made once per intent.** `PolicyEngine.evaluateStep` exists (`policy-engine.ts:187`) but has no callers; the
  executor makes no PDP call. Nothing in this revision re-authorizes immediately before each mutation.
- Governance vote route takes `approver_id`/`approver_role` from the request body with no auth middleware seen
  (`src/governance/server.ts:166-191`); approvals are in memory.
- Consequence for UCIO: the adapter speaks the *decision contract* directly to an OPA-compatible endpoint and stays
  **proposal-only** towards AEGIS itself. UCIO performs its own independent pre-mutation check. An AEGIS
  `AWAIT_APPROVAL` stays pending until independently verified by UCIO's own approval record.

## Autonomous-Cyber-Defense (`acip`)

- Already proposes (unconfirmed) contracts for this platform in `packages/aigov/integrations.py`:
  envelope `{contract, contract_version, source_system, tenant_ref, generated_at, data_label: 'synthetic'|'imported', records[≤1000]}` (`:96-103`), strict;
  `cloud-ontology-resources` 0.1 record `{provider: aws|azure|gcp|other, account_ref, region?, resource_type, resource_ref, as_of, evidence_status: declared|observed|inferred|simulated}` (`:68-74`);
  `network-dynamics-measures` 0.1 record `{node_ref, measure, value, unit: count|ratio|minutes, method_version, computed_at, evidence_status}` (`:33-39`).
- Validate-only endpoint `POST /api/v1/ai/integrations/documents/check` (`apps/api/routes/ai_graph.py:129-148`), needs a live PostgreSQL.
- Remediation proposals: `POST /plans` with `PlanCreate` (`packages/domain/contracts.py:169-179`); terminal state is
  `VERIFIED_SIMULATION`; execution is not implemented there.
- Control status vocabulary `not_assessed|unknown|pass|fail|exception|expired` (`packages/compliance/status.py:10-11`).
- Consequence for UCIO: export the `cloud-ontology-resources` 0.1 envelope from a snapshot (fixture-tested against the
  shape above); `oci`/`kubernetes`/`private` map to `other`. No live exchange.
