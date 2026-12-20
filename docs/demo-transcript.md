# Demonstration transcript

Output of `make demo` on 2026-12-20 in the build workspace (Python 3.13, about 70 s). Identifiers differ per run; figures are
deterministic for the pinned seeds. **All figures are synthetic simulation output.** The run self-checks 14 assertions and exits non-zero if
one fails. Audit timestamps are identical because the demo uses a fixed clock.

```
Applied Insight Autonomous Cloud Intelligence — offline demonstration
All data is synthetic. No cloud, cluster, tenant or external model is contacted. Execution mode: simulated only.

=== Step 1: load the four provider fixtures and the fictional Kubernetes booking workload ===
  demo-freight  fixture.aws.config                 44 events   provenance: recorded synthetic fixture
  demo-freight  fixture.azure.resourcegraph        19 events   provenance: recorded synthetic fixture
  demo-freight  fixture.billing                     9 events   provenance: recorded synthetic fixture
  demo-freight  fixture.catalog                    43 events   provenance: recorded synthetic fixture
  demo-freight  fixture.cmdb                        1 events   provenance: recorded synthetic fixture
  demo-freight  fixture.gcp.assetinventory          9 events   provenance: recorded synthetic fixture
  demo-freight  fixture.kubernetes                 52 events   provenance: recorded synthetic fixture
  demo-freight  fixture.oci.search                 11 events   provenance: recorded synthetic fixture
  demo-freight  fixture.ops                        10 events   provenance: recorded synthetic fixture
  demo-freight  fixture.otel                        7 events   provenance: recorded synthetic fixture
  demo-freight  fixture.terraform                   6 events   provenance: recorded synthetic fixture
  demo-freight  rule.R-CALL-CANDIDATE               1 events   provenance: derived by an inference rule from fixture telemetry
  demo-rival    fixture.aws.config                 40 events   provenance: recorded synthetic fixture
  demo-rival    fixture.catalog                    41 events   provenance: recorded synthetic fixture
  demo-rival    fixture.kubernetes                 26 events   provenance: recorded synthetic fixture
  demo-freight resources by provider: aws=15, azure=11, billing=9, catalog=30, gcp=9, kubernetes=25, oci=11, terraform=3
  [ok] all four clouds and the Kubernetes workload are present

=== Step 2: open the booking service: database requirement, cache fallback, trace-only analytics call ===
  declared: Booking API —dependsOn→ rate-cache (soft, needed for accept-booking, fallback orders-db)
  declared: Booking API —dependsOn→ confirmations (hard, needed for confirm-booking)
  declared: Booking API —dependsOn→ orders-db (hard, needed for accept-booking)
  inferred: Booking API —candidateDependsOn→ Analytics (at 10:10; telemetry, expires)
  observed: Booking API —calls→ Analytics (at 10:10; telemetry, expires)
  observed: Booking API —calls→ confirmations (at 10:10; telemetry, expires)
  observed: Booking API —calls→ orders-db (at 10:10; telemetry, expires)
  observed: Booking API —calls→ rate-cache (at 10:10; telemetry, expires)
  what-if cache unavailable: {'Accept freight bookings': 'Degraded', 'Confirm freight bookings': 'Operational'}
  [ok] orders-db is a hard requirement, rate-cache is soft with a database fallback, confirmations is required for confirmation only
  [ok] the analytics call is observed in traces only: no declared blocking path

=== Step 3: replay the late owner correction ===
  owner of Booking API at valid 10:15, as known at 10:20: team-dispatch-platform  (claim a_ojophsywkgljkgiarh2ua7zr, effective 09:00, recorded 09:00)
  owner of Booking API at valid 10:15, as known at 10:35: team-booking-core  (claim a_xv53hpwltaygg26kgler3flk, effective 10:00, recorded 10:30)
  both answers are historically correct: the correction was received at 10:30 and is effective from 10:00; the earlier belief is preserved, not overwritten
  [ok] both historically correct answers are preserved

=== Step 4: fork a burst scenario, simulate four policies, explain the 72-connection budget, reject ten pods ===
  scenario sc_a5oxredefyyccjbcqtscybcr forked copy-on-write from snapshot s_tnmjnpntxb3kzoz6yxmhg3wq
  inputs from the graph: api.max_replicas=8, api.max_step=1, api.min_replicas=3, api.pool_size_per_pod=8, api.ready_pods=4, database.connection_limit=80, database.reserved_connections=8, slo.accept_p95_ms=200, slo.confirmation_queue_age_s=30, workers.count=2, workers.pool_size_per_pod=4
  controller  pod-s  cost USD*  P50 ms  P95 ms  P99 ms  failed  s outside SLO  max queue age s  recover s  scale events  SLO runs  all objectives
  ----------  -----  ---------  ------  ------  ------  ------  -------------  ---------------  ---------  ------------  --------  --------------
  fixed       6000   0.0800     2030    2106    2136    18.77%  615            0.0              15         0.0           0/3       NO
  fixed-peak  12000  0.1600     78      133     162     0.00%   0              0.2              0          0.0           3/3       yes
  reactive    9840   0.1312     82      1603    2070    0.49%   90             0.2              0          8.7           0/3       NO
  forecast    8925   0.1190     79      136     167     0.00%   0              0.2              0          24.3          3/3       yes
  mpc         9580   0.1277     79      134     163     0.00%   0              0.2              0          7.7           3/3       yes
  SYNTHETIC: every latency, failure, queue-age, capacity and cost figure above is simulation output, not a measurement.
  * cost is a hypothetical rate × modelled pod-seconds, not a billed amount. 'reactive' approximates HPA; it is not HPA.
  finding: 'forecast' is the cheapest arm that met both objectives in every seed
  10 replicas: rejected.
  80 connections − 8 reserved = 72 available
  each API pod reserves a pool of 8: 72 ÷ 8 = 9 → at most 9 full pools if only API pods used the budget
  worker pools reserve 8: (72 − 8) ÷ 8 = 8 → at most 8 API pods
  10 API pods need 80 + 8 = 88 of 72: EXCEEDS the budget
  Independently, 10 exceeds the scaling policy maximum of 8.
  [ok] ten pods are rejected: 80 − 8 = 72 connections, 9 pools at most for API pods alone, 8 once worker pools are counted
  [ok] the no-action arm is reported as missing the objective

=== Step 5: the winning feasible alternative, with an explicit no-op comparison ===
  candidate                                      status    rank  pod-s  worst P95 ms  Pareto  first reason
  ---------------------------------------------  --------  ----  -----  ------------  ------  ------------------------------------------------------------------------------------------------
  set replicas to 3                              rejected        4500   2107          yes     accept P95 / failed requests objective missed in scenario 'nominal' (seed 1): P95 2107 ms, faile
  keep 4 replicas (no action)                    rejected        6000   2106                  accept P95 / failed requests objective missed in scenario 'nominal' (seed 1): P95 2106 ms, faile
  set replicas to 5                              rejected        7500   2096          yes     accept P95 / failed requests objective missed in scenario 'nominal' (seed 1): P95 2096 ms, faile
  set replicas to 6                              rejected        9000   208           yes     accept P95 / failed requests objective missed in scenario 'nominal' (seed 1): P95 208 ms, failed
  set replicas to 7                              rejected        10500  162           yes     accept P95 / failed requests objective missed in scenario 'demand +10%' (seed 1): P95 162 ms, fa
  set replicas to 8                              feasible  1     12000  143           yes
  set replicas to 9                              rejected                                     9 is outside the policy bounds [3, 8]
  set replicas to 10                             rejected                                     10 is outside the policy bounds [3, 8]
  keep 4 replicas, raise cache hit rate to 0.95  rejected        6000   2101          yes     accept P95 / failed requests objective missed in scenario 'nominal' (seed 1): P95 2101 ms, faile
  10 replicas with 6-connection pools            rejected                                     10 is outside the policy bounds [3, 8]
  no-op baseline: keep 4 replicas (no action) → rejected (worst P95 2106 ms, failed 18.9%)
  recommendation: set replicas to 8; lowest weighted cost among 1 executable candidates that pass every hard gate; only the first step 4→5 may be proposed
  [ok] a feasible plan exists (8 replicas); the first bounded step is 4→5; no-op does not meet the objective

=== Step 6: a governed 4→5 simulated proposal: two denials, then authorization and verification ===
  default mode: advise (recommendations only)
  operator switched the tenant to simulated mode explicitly (isolated synthetic state only)
  proposal on a 20-minute-old snapshot → denied: ['stale_snapshot']
  [ok] denied on stale evidence; executor calls = 0
  proposal while the policy engine is unreachable → denied: ['policy_unavailable'] (failed closed)
  [ok] denied on policy unavailability; executor calls = 0
  fresh proposal p_ojgmmsb7rhktrb2nabqckze3: set_replicas 4→5 on r_6gkidvnfzxxukv3jwdhjjbqoq5beq7za (expected version 17, bounds {'maximum': 8, 'maximum_step': 1, 'minimum': 3}, expires 2026-01-01T10:42:00.000000Z, policy demo-v1)
  digest sha256:cb4af441456588444b6d42424dbd9cf4d345c6f9a1d083e6926eafd9d8ba6d54 → state pending_approval
  independent approver approver@demo-freight approved that digest → authorized
  executed in the simulated environment → succeeded; verification over 180 s at 48.22 requests/s: P95 131 ms ≤ 200 ms, failed 0% (synthetic)
  [ok] authorized through the demo policy, applied once, verified; a repeated request did not dispatch again

=== Step 7: force a simulated regression: compensation, safe halt, audit history, observed graph unchanged ===
  5→6 with an injected database slowdown → verification regressed (P95 834 ms) → compensated; synthetic target back at 5 replicas
  [ok] the regression was compensated by a governed rollback and the restored state verified
  5→6 again, with another deployment landing during verification → halted: rollback conflicts with a later change to the target; not reverted
  runbook: docs/runbooks/halted-action.md
  [ok] safe halt: the rollback was not forced over someone else's change
  audit history of the compensated decision:
    10:41:30  —                 → proposed          by operator@demo-freight
    10:41:30  proposed          → simulated         by operator@demo-freight
    10:41:30  simulated         → evaluated         by operator@demo-freight
    10:41:30  evaluated         → pending_approval  by operator@demo-freight
    10:41:30  pending_approval  → authorized        by approver@demo-freight
    10:41:30  authorized        → preflight         by operator@demo-freight
    10:41:30  preflight         → executing         by operator@demo-freight
    10:41:30  executing         → verifying         by operator@demo-freight
    10:41:30  verifying         → compensating      by operator@demo-freight
    10:41:30  compensating      → compensated       by operator@demo-freight
    policy decisions: evaluate=pending_approval, review=allow, preflight=allow, compensate=allow
  observed store before {'events': 319, 'assertions': 475, 'projection_edges': 465} / after {'events': 319, 'assertions': 475, 'projection_edges': 465}; observed Deployment spec_replicas = 4
  [ok] the observed graph is unchanged: scenarios, experiments and simulated actions wrote no event or assertion

=== Step 8: export the bundle and replay the experiment ===
  wrote 98 files to .demo/export: decisions=5, evidence=1, experiments=6, graph=2, metrics=1, ontology=82, quality=1
  benchmark x_j3qk2tstul5w7rg534k4p45n: stored sha256:ee0ae1ef4d5e042c4118bd0b52b96d872c78228bcf459df689bfbf312561951e
            replayed sha256:ee0ae1ef4d5e042c4118bd0b52b96d872c78228bcf459df689bfbf312561951e  (tolerance: exact)
  [ok] deterministic replay matches exactly and the decision is reproducible from its id

Demonstration complete: all checks passed. No cloud or cluster was contacted and no real resource was changed.
```
