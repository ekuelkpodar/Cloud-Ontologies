# ADR 0002 — Opaque, tenant-scoped resource identity

**Status:** accepted (M0)

**Context.** Names, addresses and tags repeat across tenants and change over time. Joining on them leaks and corrupts.

**Decision.** A resource id is a hash of `(tenant, provider, partition, scope, native kind, native id)`. The tenant is
part of the hash input and of every store key. APIs take the tenant from the authenticated principal only.

**Consequences.** Same-named resources in two tenants can never collide. A foreign id is indistinguishable from a
missing one (404 with the same body). Alias/merge decisions are recorded as events; applying merges in views is not
implemented yet (`docs/limitations.md`).
