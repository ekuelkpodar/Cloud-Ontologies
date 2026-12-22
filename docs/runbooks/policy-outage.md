# Runbook — the policy engine is unavailable

**What happens.** Every policy evaluation that cannot be completed is a **denial** with the reason
`policy_unavailable`: an engine that does not answer, times out, answers with something malformed, or is configured
with an address that is not loopback. This applies when a proposal is created, when it is reviewed and again before
each execution step. Reads (inventory, questions, simulations) do not use the policy engine and keep working.

**How it shows.** A new proposal ends in the state `denied` with `policy_unavailable`; a review or an execute
request made during the outage is denied the same way. Each attempt is recorded as a policy decision with the
digest of its input.

**Steps.**
1. Find which engine is in use: `GET /v1/governance` shows `policy_engine` (`local` is in-process and cannot be
   "down"; `opa` is a separate process on loopback).
2. For `opa`: check that the process is running and has loaded `policies/replica_change.rego`, then create the
   proposal again from a current snapshot. A denied proposal is final; it is never retried by the system.
3. **Do not** switch a tenant to another engine to get a change through, and do not edit a rule to allow it. The two
   engines are tested to give the same decision for the same input; a difference between them is a defect to report.
4. If the outage is long, tell requesters that changes are paused. Nothing queues up to be run later.

There is no "break glass": no role, mode or flag executes a change without a policy decision that allows it.
