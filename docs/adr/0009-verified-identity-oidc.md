# ADR 0009 — Verified identity through OIDC/JWT, chosen by the operator

Status: accepted, 2026-12-29. Extends ADR 0007 (demo identities are not authentication).

## Decision

A deployment selects its identity mode with `ACI_AUTH`: `demo` (default, loopback only) or `oidc`.

In `oidc` mode a request carries a JWT bearer from the configured identity provider. PyJWT with the
`cryptography` backend verifies it; no signature code is written here. Checked on every request: an asymmetric
algorithm from the deployment's allow-list (never `none`, never a shared secret), a key id present in the
provider's key set, the signature, issuer, audience, expiry, not-before, issued-at, a lifetime no longer than
the deployment accepts (one hour by default) and the presence of `sub`. Tenant, subject, roles and whether the
caller is a human come from the verified claims only; no header, query value or body can name a tenant.
A token with no role this deployment knows, or for a tenant it does not serve, is refused.

Keys are read from a JWKS file the operator keeps current. The service does not fetch a key set from a URL:
an outbound request made because a token asked for an unknown key is a way to make the service call out.
An unknown key id triggers a re-read of the file, at most once a minute. Revocation is a file of subjects and
token ids, re-read when it changes; if it cannot be read, everyone is refused.

Roles are named sets of permissions (`auth.ROLE_PERMISSIONS`). Approval, dispatch and policy management are
held by humans only, whatever roles a service token carries.

The server refuses to start when the configuration is unusable: an unknown mode, a missing issuer, audience
or key file, an `http` issuer, a symmetric algorithm, or demo identities on a non-loopback address (except
inside a container whose port the host publishes on loopback, requested by a flag that says so).

## Consequences

- Nothing falls back to the demo identities: `oidc` without a verifier answers 503 to everyone.
- The synthetic demo tenants are loaded only in `demo` mode.
- Not covered here: browser login flows (the web client still sends the demo bearer), mutual TLS between
  services, database row policies, and any exchange with a real identity provider. The verifier is tested
  against keys generated in the tests, which shows the checks, not interoperability with a product.
