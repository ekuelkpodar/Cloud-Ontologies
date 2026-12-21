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
| ≥ 99 % inventory recall on an independent labelled corpus | **not evaluated** — no independent corpus exists |
| Hard-dependency precision ≥ 95 % / recall ≥ 90 % on a held-out set | **not evaluated** — only the generated fixture graph exists, which cannot be its own truth set |
| Forecast WAPE ≤ 15 % | 4–6 % on the untouched test window, but the synthetic history repeats the same hourly surge, which flatters every seasonal method. Not evidence about real demand. |
| Simulated P95 relative error ≤ 20 % against held-out data | **not evaluated** — there is no real system to compare with |
| ≥ 15 % lower modelled cost than the reactive baseline with no more objective violations | forecast arm: 8.7 % fewer pod-seconds than reactive (8928 vs 9777, 5 seeds) while reactive missed the objective in 5/5 seeds. **The 15 % target is not met.** Against the feasible fixed-peak baseline the forecast arm uses 25.6 % fewer pod-seconds. |
| Zero unauthorized mutations, zero missing audit records, successful recovery for eligible rollbacks | met in the simulated tests; one rollback is deliberately halted, not recovered, when it would overwrite a later change |
| Graph/history timings at two fixture sizes | in `experiments/benchmarks/report.md`; single machine, small sizes, in-process SQLite |

## Known gaps

- Identity merges are applied in the point-in-time view and in resource detail (reversible, history untouched); alias decisions are recorded only, by decision (ADR 0008); no lookup by alias exists. The RDF slice follows the merged view; the stored projection is a raw mirror of the history and deliberately does not.
- Remote projections (Neo4j, external RDF store) and the outbox consumer for them are not implemented; the in-process
  read model is the only projection.
- PostgreSQL: the store, scenario, governance and identity-merge suites and the HTTP operations walkthrough (background experiment jobs included) pass on a local throwaway server (45 tests); the CLI is exercised on SQLite only.
- The tree forecasting model is never trained on the demo data (two seasons of history; eight are required).
- The receding-horizon controller missed the objective in one of five seeds in an earlier run with a different
  seed set; it passes 5/5 in the committed report. Treat its margin as thin.
- Plan search is a grid over one deployment's replica count plus two illustrative alternatives. No multi-resource optimization.
- Only one operation (`set_replicas`) and one target type exist in governance.
- A proposal made in `advise` mode still carries `plan.mode: "simulated"` in its document (it stops at `evaluated`).
- Simulated targets appear only after the first execution, so fault injection has no target before then.
- The AEGIS adapter was never exchanged with a running AEGIS; the Network Dynamics Engine is not a dependency (no licence): the opt-in
  `scripts/unde-crosscheck.sh` passed against version 0.1.0, while the default suite uses the labelled local reference; the defense export contract is an unconfirmed proposal.
- `deploy/` (Dockerfile, Compose, kind manifests) was never built, run or applied. The CI workflow has passed on GitHub-hosted runners.
- Provider type strings were compared with live documentation on 2026-12-20: 23 of 36 cloud kinds are `type-verified`, 3 are `not-in-docs` (one AWS, two Azure, each confirmed absent from the whole published list) and all 10 OCI kinds remain `provisional` because the casing of returned type names is undocumented (the pack matches them in any casing). Top-level record fields were read for AWS, Azure and OCI and core fields for Kubernetes; paths inside `configuration`, `properties` and `additionalDetails` were not verified for any provider. AWS documents two record shapes (delivered items with `awsAccountId` and an object `configuration`; the API with `accountId` and a JSON string); both were read in the documentation and the pack accepts both (`docs/sources.md`).
- Extension-depth ontology modules (10 of 30) have one meaningful class, relation, example and question each, no more.
- Web client: browser tests cover all 18 questions except CQ14, 15 and 17 at phone width; a successful `resume`, a failed
  verification with compensation and the merged-record notice have no browser coverage (the public API cannot provoke
  the first; the demo data has no merge). The typed capability endpoints are not surfaced.
- Executing with the kill switch on answers HTTP 200 and permanently denies the authorized proposal; a fresh proposal and approval are needed afterwards.
- CQ15 over the API runs synchronously (about 30 s) unless `wait_seconds` is given, in which case it runs as a background job and answers 202 until done; the web client uses that form and shows the job's state and progress. Benchmark jobs count finished simulation runs; plan comparisons count finished candidates (a candidate stops at its first violation, so runs cannot be counted ahead); a single run reports none; CQ14, CQ15 and CQ17 report their snapshot times both in `time_scope` and at the top level.
- See `docs/threat-model.md` for security weaknesses.
- Until this fix (2026-12-20) the packs' `null: unknown` setting was silently ignored (YAML read the key as empty), so a field that should exist but was missing was dropped instead of stored as an explicit unknown. It is honoured now and tested; no fixture had such a gap, so no recorded result changed.
