# ADR 0007 — Demo identities are fixed tokens and the server stays on loopback

**Status:** accepted (M3)

**Context.** The walkthrough needs several roles and two tenants without an identity provider.

**Decision.** `ACI_AUTH=demo` accepts a fixed set of bearer strings mapped to principals. `aci serve` refuses a
non-loopback bind unless `--allow-non-loopback` is given. Role checks and tenant scoping are real and tested; the
proof of identity is not.

**Consequences.** Safe for a local demonstration, unusable as deployed access control. Production use needs a real
identity provider in `packages/aci/api/auth.py`.
