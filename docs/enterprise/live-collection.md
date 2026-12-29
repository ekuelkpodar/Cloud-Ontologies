# Live read-only collection — what exists and how an operator would turn it on

Status: **mock-tested only**. No adapter in this repository has been run against its provider. Nothing in the
default demo, the tests or CI opens a connection to a cloud or a cluster.

## What exists

`packages/aci/connectors/live.py` holds read-only transports for the existing `Collector`:

| Provider | Adapter | API | Tested with |
|---|---|---|---|
| Azure | `AzureResourceGraphTransport` | Resource Graph `resources` (2024-04-01), one type per scan, `$skipToken` paging | fake sender, documented shapes |
| Google Cloud | `GcpAssetInventoryTransport` | Cloud Asset Inventory v1 `assets.list`, `pageToken` paging | fake sender, documented shapes |
| Kubernetes | `KubernetesListTransport` | list with `limit` / `continue`, one namespace when the scope names one | fake sender, documented shapes |
| AWS | `AwsConfigTransport` | AWS Config `ListDiscoveredResources` + `BatchGetResourceConfig` through an injected SDK client | fake client |
| OCI | none | — | blocked: the search response shape is unverified |

Shared rules, each covered by `tests/contract/test_live_transports.py`:

- Requests go to one allow-listed host, over https, with GET or POST only. A transport has no write method.
- A request budget and a timeout come from the profile. A source's retry-after is honoured, capped at 120 s.
- 401/403 is `access_denied`, 429 (or Azure's `RateLimiting` error code) is `throttled`, 410 is an expired
  page token, any other status or an unexpected response shape is a failed scan.
- Only a scan that completed from its first page may retire resources. A denied, failed, throttled-out,
  truncated or resumed scan retires nothing.
- Kubernetes Secrets and ConfigMaps are refused before a request is built.
- The transport's log holds method, path and status: no header, no body, no token.

## The gate

A scan needs all of: `ACI_LIVE_READ=1` on the command that runs it; a profile file written by the operator
(`provider`, `scope`, `kinds`, `host`, `acknowledged_by`, `expires_at`, optional `max_requests`, `timeout_s`,
`page_size`); the profile not expired. A profile with a field that looks like a credential is refused: identities
come from the workload's own credential chain, never from this file.

    ACI_LIVE_READ=1 aci live-check --profile profile.json     # validates and reports; sends nothing

## What is missing before a real scan

1. A sender. This build carries no provider SDK and no credential chain on purpose. An operator supplies
   an SDK client (AWS) or an authorized HTTP client and token source (the others).
2. A read-only identity, separate from any executor identity. Suggested starting points, to be checked by the
   operator against the provider's current documentation, not verified here: Azure `Reader` on the
   subscription; Google Cloud `roles/cloudasset.viewer` on the project; AWS `config:ListDiscoveredResources`
   and `config:BatchGetResourceConfig`; a Kubernetes Role with `list` on the collected kinds in one namespace.
3. A first run against a sandbox, with its payloads redacted and committed as known-good fixtures, and the
   adapter's row in the requirements matrix moved from mock-tested to lab-verified.

Not documented by the providers' pages that were read, and therefore handled generically: the HTTP status of
an Azure Resource Graph throttle, the error returned for an expired Azure or Google page token, and whether
Kubernetes sends `Retry-After` on a priority-and-fairness rejection.
