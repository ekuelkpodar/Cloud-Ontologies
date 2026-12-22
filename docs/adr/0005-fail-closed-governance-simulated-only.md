# ADR 0005 — Governance fails closed and only simulated execution exists

**Status:** accepted (M6)

**Context.** The brief authorizes no live change. The inspected AEGIS revision decides once per intent and cannot bind
a decision to a plan digest and a state version.

**Decision.** Default mode is `advise`. `simulated` must be switched on explicitly per tenant and acts only on
isolated `sim_targets` rows. Lab modes are refused. Policy results that are missing, malformed, late or unavailable
are denials. Every step rechecks preconditions. Approval is by a different principal over the exact plan digest.
The AEGIS adapter builds and interprets messages but never dispatches on them.

**Consequences.** There is no code path from this repository to a cluster or provider API. Enabling a lab mode later
requires a new executor, the checks in `deploy/lab/README.md` and explicit authorization.

**Owner decision, 2026-12-22: the policy engine stays loopback-only.** The API calls an OPA server only at a loopback
address and refuses any other URL. In `deploy/compose.yaml` the OPA container therefore remains reachable but unused by
the API, which decides with the local engine; the real-OPA tests run against a local binary. Allowing a named in-network
policy host was considered and not taken. Reopening this needs the owner's word, not a configuration change.
