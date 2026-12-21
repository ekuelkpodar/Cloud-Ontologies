# ADR 0008 — Alias decisions are recorded, never applied as keys

**Status:** accepted (after M8)

**Context.** `record_identity_decision` accepts three decisions: `merge`, `reverse` and `alias`. Merges are applied in
the point-in-time view (`GraphView`) and can be reversed. An alias says that a name of some kind (a Kubernetes
`namespace/name`, an old ARN, a hostname) refers to a resource. The alias text is stored only as a tenant-scoped hash.

**Decision.** Aliases do not change any view. They never join two records, never become part of an identity, and no
query resolves a resource through one. Two records are treated as one resource only through an explicit `merge`.

**Why.** Names, addresses and tags are reused across tenants, accounts and time; treating one as a key is the failure
the identity model exists to prevent. A wrong merge is visible and reversible; a wrong alias join would be silent.

**Consequences.** An alias is an audit record. The lookup "which resources did this name point to at time T?"
(`aci.graph.aliases.lookup`, `POST /v1/aliases/lookup`) is tenant-scoped and time-scoped, returns every candidate
rather than one answer, honours reversals, and is not used by `GraphView`. The alias text is sent in the request
body and compared by hash; it is never stored.
