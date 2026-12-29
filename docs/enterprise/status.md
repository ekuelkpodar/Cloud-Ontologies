# Enterprise extension — status

Dated log of what landed, with the commit and the command that shows it. Newest first.
The per-workstream summary is `docs/enterprise/requirements-matrix.md`.

## 2026-12-29 — M1 / W03 verified identity (first slice)

- `ACI_AUTH=oidc`: bearer JWTs verified by PyJWT against a JWKS file (ADR 0009). New dependency group `auth`
  (PyJWT 2.15.1, cryptography 51.0.1), locked.
- Tested refusals: expired, not yet valid, wrong issuer, wrong audience, missing claims, over-long lifetime,
  tampered signature, changed claims, `alg: none`, public key used as a shared secret, unknown key id, unknown
  tenant, no known role, revoked subject or token, unreadable revocation list (denies).
- Key rotation without restart, rate-limited; an unreadable key set keeps the keys already held.
- Every operation in the API document answers 401 without a valid credential, in both modes (every operation
  in the document; health, the API page and the contract are public). An unconfigured provider answers 503 to all.
- The server refuses to start with demo identities on a non-loopback address, an unknown mode or incomplete
  OIDC settings. The compose profile uses a flag named for what it does.
- Open in W03: permissions are defined and tested but routes still check roles; browser login; mTLS; row
  policies; the worker and CLI paths are not yet covered by the permission matrix.

## 2026-12-29 — M0 baseline

- Brief saved verbatim as `docs/enterprise/implementation-brief.md`.
- Baseline taken at `ba9fb79`: `make validate`, `make demo`, `make ci` (478 tests), PostgreSQL lane (49) and
  browser tests (15) all pass; figures and versions in `implementation-plan.md`.
- Inventory traced in code for all 15 workstreams (`requirements-matrix.md`). Two have no implementation
  at baseline (W06, W07); the rest exist in an offline or fixture-tested form.
- Nothing in the repository is verified against a real provider, identity provider, broker, lab or sibling
  service, and this extension does not change that without an operator's authorization.
