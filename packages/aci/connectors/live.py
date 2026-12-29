"""Read-only live transports, off unless an operator turns them on (enterprise brief W01).

Nothing in this module opens a connection by being imported or constructed. A transport is given a `send`
callable (or an SDK client) by whoever starts a scan; the tests give it a fake. The only place that would
build a real HTTP client is an operator's explicit command with a `LiveProfile` that says who allowed the
scan, for which provider scope, until when, and with how many requests.

Every transport is read-only by construction: it issues list and query requests only, to one allow-listed
host, and it has no method that changes anything. A failed, denied, throttled-out or truncated scan is
reported as such to the `Collector`, which never reconciles deletions from an incomplete scan.

Status of each adapter is recorded in `docs/enterprise/requirements-matrix.md`: all are mock-tested against
documented response shapes; none has been run against its provider from this repository.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

from ucio.temporal import parse_ts

from .collect import Page

PROVIDERS = ("aws", "azure", "gcp", "oci", "kubernetes")
MAX_RETRY_AFTER_S = 120.0


class LiveRefused(Exception):
    """A live scan was asked for without everything that permits one."""


@dataclass(frozen=True)
class LiveProfile:
    """What an operator allowed. Loaded from a file they wrote; no field has a permissive default."""
    provider: str
    scope: str                       # subscription, project, account/region, compartment or cluster/namespace
    kinds: tuple[str, ...]
    host: str                        # the one host requests may go to
    acknowledged_by: str             # the person who allows this read-only scan
    expires_at: str                  # an instant; after it the profile is refused
    max_requests: int = 200
    timeout_s: float = 20.0
    page_size: int = 100

    def __post_init__(self) -> None:
        if self.provider not in PROVIDERS:
            raise LiveRefused(f"provider must be one of {list(PROVIDERS)}")
        if not self.scope or not self.kinds or not self.acknowledged_by.strip():
            raise LiveRefused("a live profile names its scope, its kinds and the person who allowed the scan")
        if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:\d{1,5})?", self.host):
            raise LiveRefused("host is a bare host name, optionally with a port")
        if not (1 <= self.max_requests <= 10000) or not (1 <= self.timeout_s <= 120) or not (1 <= self.page_size <= 1000):
            raise LiveRefused("max_requests is 1-10000, timeout_s 1-120 and page_size 1-1000")
        parse_ts(self.expires_at)

    @classmethod
    def load(cls, path: str | Path, *, now: str, env: Mapping[str, str] | None = None) -> LiveProfile:
        """Refuses unless the environment opts in AND the file exists AND it has not expired. The file holds no
        credential: a key that looks like one is refused so that nobody starts keeping secrets here."""
        env = os.environ if env is None else env
        if env.get("ACI_LIVE_READ") != "1":
            raise LiveRefused("live collection is off: set ACI_LIVE_READ=1 for this command to turn it on")
        try:
            document = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise LiveRefused(f"the live profile cannot be read: {type(exc).__name__}") from None
        if not isinstance(document, dict):
            raise LiveRefused("the live profile is a JSON object")
        secretish = [k for k in document if any(word in k.lower() for word in ("secret", "password", "token", "key", "credential"))]
        if secretish:
            raise LiveRefused(f"a live profile holds no credentials (found {sorted(secretish)}); identities come from the workload's own credential chain")
        unknown = set(document) - {"provider", "scope", "kinds", "host", "acknowledged_by", "expires_at", "max_requests", "timeout_s", "page_size"}
        if unknown:
            raise LiveRefused(f"unknown live profile fields: {sorted(unknown)}")
        try:
            profile = cls(**{**document, "kinds": tuple(document.get("kinds") or ())})
        except TypeError as exc:
            raise LiveRefused(f"incomplete live profile: {exc}") from None
        if parse_ts(profile.expires_at) <= parse_ts(now):
            raise LiveRefused("the live profile has expired; the operator has to renew it")
        return profile


@dataclass
class Request:
    method: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    body: dict | None = None
    timeout_s: float = 20.0


@dataclass
class Response:
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: Any = None


Send = Callable[[Request], Response]


def _retry_after(headers: Mapping[str, str], *names: str) -> float | None:
    lowered = {k.lower(): v for k, v in headers.items()}
    for name in names:
        raw = lowered.get(name.lower())
        if raw is None:
            continue
        try:
            if ":" in raw:                                   # hh:mm:ss, as some quota headers are written
                hours, minutes, seconds = (float(part) for part in raw.split(":"))
                value = hours * 3600 + minutes * 60 + seconds
            else:
                value = float(raw)
        except ValueError:
            continue
        if value >= 0:
            return min(value, MAX_RETRY_AFTER_S)
    return None


class HttpListTransport:
    """Shared behaviour of the HTTP adapters: one host, https only, GET or POST only, a request budget, a timeout,
    and one place where a provider's answer becomes a `Page`. A subclass says how to ask for a page of a kind and
    how to read records and the next cursor out of the answer."""
    read_only = True
    retry_headers: tuple[str, ...] = ("Retry-After",)

    def __init__(self, profile: LiveProfile, send: Send, authorization: Callable[[], str]):
        self.profile, self._send, self._authorization = profile, send, authorization
        self.requests = 0
        self.log: list[dict] = []                            # method, path, status: never headers, never bodies

    def build(self, native_kind: str, cursor: str | None) -> Request:
        raise NotImplementedError

    def read(self, native_kind: str, body: Any) -> tuple[list[dict], str | None, str | None]:
        """(records, next cursor, why the result is incomplete or None)"""
        raise NotImplementedError

    def rate_limited(self, response: Response) -> bool:
        """A provider that signals throttling in the error body rather than by status says so here."""
        return False

    def fetch(self, native_kind: str, cursor: str | None) -> Page:
        if native_kind not in self.profile.kinds:
            return Page(status="unsupported", detail="kind not allowed by the live profile")
        if self.requests >= self.profile.max_requests:
            return Page(status="error", detail="request budget of the live profile exhausted")
        request = self.build(native_kind, cursor)
        parts = urlsplit(request.url)
        if parts.scheme != "https" or parts.netloc != self.profile.host or request.method not in ("GET", "POST"):
            raise LiveRefused("a live transport built a request outside its profile")     # a programming error, never sent
        request.timeout_s = self.profile.timeout_s
        request.headers = {**request.headers, "Authorization": self._authorization(), "Accept": "application/json"}
        self.requests += 1
        try:
            response = self._send(request)
        except TimeoutError:
            self.log.append({"method": request.method, "path": parts.path, "status": "timeout"})
            return Page(status="error", detail="timed out")
        except Exception as exc:                             # noqa: BLE001 — a transport failure is a failed page, never a crash
            self.log.append({"method": request.method, "path": parts.path, "status": type(exc).__name__})
            return Page(status="error", detail=f"transport error: {type(exc).__name__}")
        self.log.append({"method": request.method, "path": parts.path, "status": response.status})
        if response.status == 429 or self.rate_limited(response) \
                or (response.status == 503 and _retry_after(response.headers, *self.retry_headers) is not None):
            return Page(status="throttled", detail=f"HTTP {response.status}", retry_after_s=_retry_after(response.headers, *self.retry_headers))
        if response.status in (401, 403):
            return Page(status="access_denied", detail=f"HTTP {response.status}")
        if response.status == 410:
            return Page(status="error", detail="the page token expired; the next scan starts from the beginning")
        if response.status != 200:
            return Page(status="error", detail=f"HTTP {response.status}")
        try:
            records, following, incomplete = self.read(native_kind, response.body)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            return Page(status="error", detail=f"unexpected response shape: {type(exc).__name__}")     # schema drift: quarantine the scan
        if incomplete:
            return Page(status="error", detail=incomplete)
        return Page(records=records, next_cursor=following)


class AzureResourceGraphTransport(HttpListTransport):
    """Azure Resource Graph `resources` query, one resource type per scan, paged by `$skipToken`."""
    retry_headers = ("Retry-After", "x-ms-user-quota-resets-after")
    api_version = "2024-04-01"

    def build(self, native_kind: str, cursor: str | None) -> Request:
        if "'" in native_kind or "|" in native_kind:
            raise LiveRefused("not a resource type")
        table = "resourcecontainers" if native_kind.lower().startswith("microsoft.resources/") else "resources"
        options: dict[str, Any] = {"$top": self.profile.page_size, "resultFormat": "objectArray"}
        if cursor:
            options["$skipToken"] = cursor
        body = {"subscriptions": [self.profile.scope.removeprefix("subscription/")],     # the store's scope carries a prefix; the API takes the bare id
                 "query": f"{table} | where type =~ '{native_kind}' | order by id asc", "options": options}
        return Request("POST", f"https://{self.profile.host}/providers/Microsoft.ResourceGraph/resources?api-version={self.api_version}", body=body)

    def rate_limited(self, response: Response) -> bool:
        # The documentation names the error code and the quota headers but not the status, so the code decides.
        body = response.body if isinstance(response.body, dict) else {}
        return response.status != 200 and isinstance(body.get("error"), dict) and body["error"].get("code") == "RateLimiting"

    def read(self, native_kind, body):
        rows = body["data"]
        if not isinstance(rows, list):
            raise TypeError("data is not a list of rows")
        following = body.get("$skipToken")
        truncated = body.get("resultTruncated") == "true" and not following
        return rows, following, "the result was truncated and no continuation was given" if truncated else None


class GcpAssetInventoryTransport(HttpListTransport):
    """Cloud Asset Inventory `assets.list` with resource content, one asset type per scan, paged by `pageToken`."""

    def build(self, native_kind: str, cursor: str | None) -> Request:
        query = {"assetTypes": native_kind, "contentType": "RESOURCE", "pageSize": self.profile.page_size}
        if cursor:
            query["pageToken"] = cursor
        return Request("GET", f"https://{self.profile.host}/v1/{self.profile.scope}/assets?{urlencode(query)}")

    def read(self, native_kind, body):
        assets = body.get("assets", [])                      # an empty page has no `assets` member
        if not isinstance(assets, list):
            raise TypeError("assets is not a list")
        return assets, body.get("nextPageToken") or None, None


class KubernetesListTransport(HttpListTransport):
    """Kubernetes list with `limit` and `continue`, restricted to one namespace when the scope names one
    (`cluster/namespace`). Secrets are never listed: the kind is refused before any request is built."""
    PATHS = {"Pod": "/api/v1/{ns}pods", "Service": "/api/v1/{ns}services", "Deployment": "/apis/apps/v1/{ns}deployments",
             "StatefulSet": "/apis/apps/v1/{ns}statefulsets", "ReplicaSet": "/apis/apps/v1/{ns}replicasets", "Namespace": "/api/v1/namespaces",
             "Node": "/api/v1/nodes", "Ingress": "/apis/networking.k8s.io/v1/{ns}ingresses",
             "HorizontalPodAutoscaler": "/apis/autoscaling/v2/{ns}horizontalpodautoscalers", "ConfigMap": None, "Secret": None}

    def __init__(self, profile: LiveProfile, send: Send, authorization: Callable[[], str]):
        super().__init__(profile, send, authorization)
        self.resource_versions: dict[str, str] = {}          # the collection's version at the first page: a watch can start here

    def build(self, native_kind: str, cursor: str | None) -> Request:
        template = self.PATHS.get(native_kind)
        if template is None:
            raise LiveRefused(f"{native_kind} is not collected: its content is configuration or secret data" if native_kind in self.PATHS
                              else f"{native_kind} has no list path in this adapter")
        namespace = self.profile.scope.split("/", 1)[1] if "/" in self.profile.scope else None
        path = template.format(ns=f"namespaces/{namespace}/" if namespace and "{ns}" in template else "")
        query: dict[str, Any] = {"limit": self.profile.page_size}
        if cursor:
            query["continue"] = cursor
        return Request("GET", f"https://{self.profile.host}{path}?{urlencode(query)}")

    def fetch(self, native_kind: str, cursor: str | None) -> Page:
        try:
            return super().fetch(native_kind, cursor)
        except LiveRefused as exc:
            return Page(status="unsupported", detail=str(exc))

    def read(self, native_kind, body):
        items = body["items"]
        if not isinstance(items, list):
            raise TypeError("items is not a list")
        meta = body.get("metadata") or {}
        if meta.get("resourceVersion") and native_kind not in self.resource_versions:
            self.resource_versions[native_kind] = str(meta["resourceVersion"])
        version = body.get("apiVersion", "v1")
        return [{"apiVersion": version, "kind": native_kind, **item} for item in items], meta.get("continue") or None, None


class AwsConfigTransport:
    """AWS Config through an injected SDK client (the SDK signs requests; no signing code lives here).
    Lists the discovered resources of one type, then reads their configuration items in batches. The cursor is
    the service's `nextToken`. `client` needs `list_discovered_resources` and `batch_get_resource_config`."""
    read_only = True
    BATCH = 100

    def __init__(self, profile: LiveProfile, client: Any):
        self.profile, self.client, self.requests = profile, client, 0

    def _call(self, name: str, **arguments) -> dict:
        if self.requests >= self.profile.max_requests:
            raise _Budget()
        self.requests += 1
        return getattr(self.client, name)(**arguments)

    def fetch(self, native_kind: str, cursor: str | None) -> Page:
        if native_kind not in self.profile.kinds:
            return Page(status="unsupported", detail="kind not allowed by the live profile")
        try:
            arguments: dict[str, Any] = {"resourceType": native_kind, "limit": min(self.profile.page_size, self.BATCH), "includeDeletedResources": False}
            if cursor:
                arguments["nextToken"] = cursor
            listing = self._call("list_discovered_resources", **arguments)
            keys = [{"resourceType": r["resourceType"], "resourceId": r["resourceId"]} for r in listing.get("resourceIdentifiers", [])]
            items: list[dict] = []
            pending = keys
            for _ in range(3):                               # the service may hand keys back unprocessed: ask again, a bounded number of times
                if not pending:
                    break
                batch = self._call("batch_get_resource_config", resourceKeys=pending)
                items += batch.get("baseConfigurationItems", [])
                pending = batch.get("unprocessedResourceKeys", [])
            if pending:
                return Page(status="error", detail=f"{len(pending)} configuration items were not returned")
            return Page(records=items, next_cursor=listing.get("nextToken") or None)
        except _Budget:
            return Page(status="error", detail="request budget of the live profile exhausted")
        except Exception as exc:                             # noqa: BLE001 — classified by the SDK's error code, never re-raised
            code = str(getattr(exc, "response", {}).get("Error", {}).get("Code", "")) or type(exc).__name__
            if "Throttl" in code or code == "LimitExceededException":
                return Page(status="throttled", detail=code)
            if "AccessDenied" in code or "UnauthorizedOperation" in code or "UnrecognizedClient" in code:
                return Page(status="access_denied", detail=code)
            if code == "InvalidNextTokenException":
                return Page(status="error", detail="the page token expired; the next scan starts from the beginning")
            return Page(status="error", detail=code)


class _Budget(Exception):
    pass


TRANSPORTS: dict[str, type] = {"azure": AzureResourceGraphTransport, "gcp": GcpAssetInventoryTransport,
                               "kubernetes": KubernetesListTransport, "aws": AwsConfigTransport}
# OCI has no adapter: its search response shape is still unverified (see docs/limitations.md), and a transport
# written from an unverified shape would only look like coverage.
