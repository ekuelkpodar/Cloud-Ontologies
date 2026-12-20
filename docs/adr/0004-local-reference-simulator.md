# ADR 0004 — A small local queueing simulator is the reference twin

**Status:** accepted (M4)

**Context.** The sibling Network Dynamics Engine has no M/M/c or Jackson model in the inspected revision and no
licence, so it can be neither vendored nor relied on. Connectivity statistics are not evidence of availability.

**Decision.** `packages/aci/twin/des.py` is a heap-based discrete-event simulator of the booking path (pods, database
concurrency, cache fallback, confirmation queue and workers) with seeded streams; `fluid.py` gives closed-form
backlog checks. Parameters live in `fixtures/twin/reference-workload.yaml` and are labelled uncalibrated.

**Consequences.** Results are reproducible bit for bit (digest replay) and explainable (for example the 72-connection
budget). They are **not** predictions about any real system. The external engine stays an optional cross-check for the
two models whose semantics match.
