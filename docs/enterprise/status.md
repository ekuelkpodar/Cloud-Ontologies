# Enterprise extension — status

Dated log of what landed, with the commit and the command that shows it. Newest first.
The per-workstream summary is `docs/enterprise/requirements-matrix.md`.

## 2026-12-29 — M0 baseline

- Brief saved verbatim as `docs/enterprise/implementation-brief.md`.
- Baseline taken at `ba9fb79`: `make validate`, `make demo`, `make ci` (478 tests), PostgreSQL lane (49) and
  browser tests (15) all pass; figures and versions in `implementation-plan.md`.
- Inventory traced in code for all 15 workstreams (`requirements-matrix.md`). Two have no implementation
  at baseline (W06, W07); the rest exist in an offline or fixture-tested form.
- Nothing in the repository is verified against a real provider, identity provider, broker, lab or sibling
  service, and this extension does not change that without an operator's authorization.
