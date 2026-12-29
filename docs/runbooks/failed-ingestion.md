# Runbook — an ingestion failed or is incomplete

**How it shows.** `GET /v1/quality` (the Quality page) lists each source and kind with a scan status:
`complete`, `partial`, `throttled`, `access_denied`, `unsupported` or `error`, the quarantine counts by reason, the
kinds no mapping pack recognised, and references to resources that were never seen.

**What the system has already done.**
- A scan that did not complete **deletes nothing**: a missing record only ends a resource's validity when the scan
  for that kind and scope completed. So a failed scan leaves the inventory as it was, and growing older.
- A record that failed validation is in quarantine with a reason; the rest of its batch was accepted.
- Secrets and sensitive fields were removed before anything was stored, including in quarantine.
- A partial scan stored its cursor; the next run of the same source continues from it.

**Steps.**
1. Read the status and detail of the affected source on the Quality page.
2. `throttled` or `partial`: run the same ingestion again; it resumes. Sending the same records twice is safe
   (duplicates are counted, not stored twice).
3. `access_denied` or `unsupported`: the source cannot provide this kind. Nothing to retry; the inventory for that
   kind is unknown, not empty. Answers that depend on it say so in their limitations.
4. Quarantine: read the reasons. `clock_skew_rejected` means the sender's clock is far ahead; `schema` reasons mean
   the record does not match the envelope; fix the sender and send again. There is no "release from quarantine".
5. Unmapped kinds: the provider type has no mapping. Add it to the mapping pack under `ontology/mappings/` and run
   `ucio codegen`; until then the resources are stored with their native kind and no class-specific meaning.
6. Before acting on the graph, check freshness: a proposal is refused by policy when its snapshot or metrics are
   older than the policy allows, or when the graph read model is behind the store.

**Do not** mark a failed scan complete, and do not delete resources by hand to "match" the provider.

Fixture packs are loaded with `POST /v1/ingestions`; envelopes are accepted for the caller's own tenant with
`POST /v1/ingest/events` and pass through the durable ingestion log (`GET /v1/ingest/health` shows lag and
records set aside after repeated failures). No connector reaches a provider.
