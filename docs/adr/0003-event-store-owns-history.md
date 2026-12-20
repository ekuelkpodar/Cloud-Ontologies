# ADR 0003 — An append-only bitemporal store owns history; graphs are projections

**Status:** accepted (M2)

**Context.** Operators ask what was true and what was believed at a time. Graph databases and RDF datasets are good
read models and poor systems of record for corrections.

**Decision.** Events and assertions (valid interval × recorded interval, source, evidence kind) live in one
transactional store with migrations: SQLite for the zero-credential demo, PostgreSQL for the integration lane. The
graph read model and RDF slice are rebuilt from it; parity is checked by digest. No dual writes.

**Consequences.** Late corrections never destroy earlier beliefs. A projection can be dropped at any time. Remote
projections (for example Neo4j) would need the outbox with checkpoints; none is implemented.
