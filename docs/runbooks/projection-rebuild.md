# Runbook — rebuild the graph projection

The event/assertion store is the record. The graph read model can be dropped and rebuilt at any time.

1. `make projection-rebuild` (or `aci projection-rebuild --data-dir <dir>`).
2. Expect `"identical": true` and `"consistent_with_store": true`. The two digests are the projection before and
   after the rebuild.
3. If `identical` is false the old projection was stale or damaged; the rebuilt one is now authoritative. Check
   `GET /v1/quality` for projection lag and investigate what wrote to the store without projecting.
4. If `consistent_with_store` is false, stop and file a defect: the projector disagrees with the history query.
   While the read model is behind the store, the policy denies every proposal and execution with the reason
   `stale_projection` (a compensation is not held back by it); `GET /v1/quality` shows the lag.

Never repair a projection by editing it. Never copy a projection between data directories or tenants.
