# Runbook — a governed replica change (simulated)

Applies to the `simulated` mode only. No other execution mode exists.

1. **Check mode.** `GET /v1/governance` — default is `advise`. An operator switches to `simulated` with
   `PUT /v1/governance {"mode": "simulated"}`. The kill switch in the same document stops everything.
2. **Evidence.** Create a snapshot (`POST /v1/snapshots`), fork a scenario, run an experiment or plan comparison.
   Snapshots and metrics older than 300 s are refused as stale.
3. **Propose** one bounded step (`POST /v1/proposals`): target, from, to, experiment id. The plan gets a digest,
   an expected target version and an expiry (120 s).
4. **Policy** evaluates: tenant, approved target, bounds [3, 8], step ≤ 1, connection headroom, cooldown 60 s,
   at most 4 actions per hour, evidence freshness, controller ownership. Any failure or an unreachable engine → `denied`.
5. **Approve** as a *different* principal over the same digest (`POST /v1/proposals/{id}/review`). A changed plan
   needs a fresh approval.
6. **Execute** (`POST /v1/proposals/{id}/execute`). Preflight repeats every check against reloaded state. The
   simulated target changes by compare-and-set. A repeated execute request does not dispatch twice.
7. **Verify.** A verification run compares P95 and failures to the objective. Pass → `succeeded`.
   Regression → `compensating` → rollback through the same checks → `compensated`.
8. **Audit.** `GET /v1/decisions/{id}` or `aci explain decision <id>` shows transitions, policy decisions with input
   digests, approvals and verification. CQ16 and CQ17 answer "why denied" and "can it be reproduced".

Denials are final for that proposal. Create a new proposal after fixing the cause; never edit one.
