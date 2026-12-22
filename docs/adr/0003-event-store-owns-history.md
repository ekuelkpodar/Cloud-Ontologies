# ADR 0003 — An append-only bitemporal store owns history; graphs are projections

**Status:** accepted (M2)

**Context.** Operators ask what was true and what was believed at a time. Graph databases and RDF datasets are good
read models and poor systems of record for corrections.

**Decision.** Events and assertions (valid interval × recorded interval, source, evidence kind) live in one
transactional store with migrations: SQLite for the zero-credential demo, PostgreSQL for the integration lane. The
graph read model and RDF slice are rebuilt from it; parity is checked by digest. No dual writes.

**Consequences.** Late corrections never destroy earlier beliefs. A projection can be dropped at any time. Remote
projections use the outbox with their own checkpoint; a Neo4j projection is implemented that way
(`packages/aci/graph/remote.py`, added 2026-12-22), filled on demand and never read by the API.
