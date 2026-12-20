# ADR 0006 — Explanations use typed capabilities and templates, not an external model

**Status:** accepted (M6)

**Context.** Infrastructure data must not leave the workspace by default, and external text must be treated as data.

**Decision.** `packages/aci/agent` exposes typed, tenant-scoped, budgeted capabilities (query, simulate, compare,
explain, propose). Explanations such as "why not ten replicas" are deterministic templates over computed facts.
No model client exists in the code base.

**Consequences.** Answers are reproducible and cite evidence. Natural-language flexibility is limited. A future model
integration would sit behind the same capabilities and an explicit opt-in.
