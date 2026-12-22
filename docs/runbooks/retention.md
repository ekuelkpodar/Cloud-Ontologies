# Runbook — retention

**State of the implementation: there is no retention mechanism.** Nothing expires. Every event, every version of
every statement, every metric point, snapshot, experiment, proposal and audit row is kept until the tenant is removed
(`tenant-offboarding.md`) or the store is deleted. This is deliberate for history and a gap for retention.

What that means in practice:

| Data | Grows with | Can it be trimmed today? |
|---|---|---|
| Events and statements | every scan and every change | no — removing them would break "what did we believe at time X" |
| Metric points | every sample | no command; the largest table in a real deployment |
| Quarantined records | every rejected record | no command; they hold the redacted record and the reason |
| Experiments (results and series) | every simulation | no command |
| Request quota counters, idempotency keys | API traffic | in memory; gone at restart |

If a retention period is required, it has to be designed first; the points that need a decision are whether history
before the cut-off may be collapsed into one snapshot, whether metric points may be down-sampled, and how a decision
record keeps its evidence when the evidence is older than the period. Until then: size the disk for growth, and use
tenant removal when a tenant's data must go entirely.

Do not delete rows by hand: statements reference events, decisions reference snapshots and policy inputs by digest,
and a partial delete leaves records that can no longer be explained.
