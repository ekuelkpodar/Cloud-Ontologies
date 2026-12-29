"""Live read-only transports, exercised with fake senders only. Nothing here opens a connection; the response
shapes are the documented ones (docs/sources.md, read 2026-12-29), not captured from a provider."""
import json

import pytest

from aci.connectors import live
from aci.connectors.collect import Collector
from aci.connectors.live import LiveProfile, LiveRefused, Response

NOW = "2026-01-01T10:00:00Z"


@pytest.fixture
def demo_pipeline_with_azure(loader):
    """A store that already knows one recorded Azure virtual machine, so that a later scan could retire it."""
    from aci.connectors.collect import RecordedTransport
    from aci.connectors.mapping import load_packs
    from aci.ingestion.pipeline import IngestContext
    from tests.conftest import A, T
    from ucio.paths import fixtures_dir

    kind, scope = "microsoft.compute/virtualmachines", "subscription/00000000-0000-0000-0000-0000000000a1"
    pack, ctx = load_packs()["azure"], IngestContext(A, "tester")
    loader.clock.set(T("08:05"))
    first = Collector(loader.pipeline, pack, RecordedTransport.from_file(fixtures_dir() / "raw/azure/resource-graph-recording.json"))
    out = first.collect(ctx, scope=scope, kinds=[kind], scan_id="recorded", observed_at=T("08:00"))
    assert out.coverage == {kind: "complete"}
    loader.clock.set(T("10:35"))
    return loader.pipeline, ctx, pack, kind, scope, 1


def profile(provider, scope, kinds, host, **extra):
    return LiveProfile(provider=provider, scope=scope, kinds=tuple(kinds), host=host, acknowledged_by="owner@example.test",
                       expires_at="2026-01-02T00:00:00Z", **extra)


class Fake:
    def __init__(self, *answers):
        self.answers, self.seen = list(answers), []

    def __call__(self, request):
        self.seen.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def token():
    return "Bearer not-a-real-token"


# ------------------------------------------------------------------------------------------ the gate
def test_a_live_profile_needs_an_opt_in_a_named_person_and_an_unexpired_date(tmp_path):
    path = tmp_path / "profile.json"
    good = {"provider": "azure", "scope": "00000000-0000-0000-0000-0000000000a1", "kinds": ["microsoft.compute/virtualmachines"],
            "host": "management.azure.com", "acknowledged_by": "owner@example.test", "expires_at": "2026-01-02T00:00:00Z"}
    path.write_text(json.dumps(good))
    with pytest.raises(LiveRefused, match="ACI_LIVE_READ=1"):
        LiveProfile.load(path, now=NOW, env={})
    with pytest.raises(LiveRefused, match="ACI_LIVE_READ=1"):
        LiveProfile.load(path, now=NOW, env={"ACI_LIVE_READ": "true"})
    assert LiveProfile.load(path, now=NOW, env={"ACI_LIVE_READ": "1"}).max_requests == 200
    with pytest.raises(LiveRefused, match="expired"):
        LiveProfile.load(path, now="2026-01-02T00:00:00Z", env={"ACI_LIVE_READ": "1"})
    with pytest.raises(LiveRefused, match="cannot be read"):
        LiveProfile.load(tmp_path / "missing.json", now=NOW, env={"ACI_LIVE_READ": "1"})
    for change, why in (({"acknowledged_by": " "}, "person who allowed"), ({"kinds": []}, "its kinds"), ({"provider": "ibm"}, "provider must be"),
                        ({"host": "https://management.azure.com/x"}, "bare host"), ({"host": "evil.test/management.azure.com"}, "bare host"),
                        ({"max_requests": 10**9}, "max_requests"), ({"client_secret": "x"}, "holds no credentials"),
                        ({"api_token": "x"}, "holds no credentials"), ({"region": "eastus"}, "unknown live profile fields")):
        path.write_text(json.dumps(good | change))
        with pytest.raises(LiveRefused, match=why):
            LiveProfile.load(path, now=NOW, env={"ACI_LIVE_READ": "1"})
    for missing in ("acknowledged_by", "expires_at", "host", "scope"):
        path.write_text(json.dumps({k: v for k, v in good.items() if k != missing}))
        with pytest.raises(LiveRefused):
            LiveProfile.load(path, now=NOW, env={"ACI_LIVE_READ": "1"})


# ------------------------------------------------------------------------------------------ shared behaviour
def test_requests_stay_inside_the_profile_and_failures_become_pages_not_crashes():
    p = profile("gcp", "projects/freight-demo", ["compute.googleapis.com/Instance"], "cloudasset.googleapis.com", max_requests=4)
    send = Fake(Response(200, {}, {"assets": [{"name": "a"}], "nextPageToken": "t2"}), Response(429, {"Retry-After": "7"}),
                TimeoutError(), ConnectionError("reset"))
    t = live.GcpAssetInventoryTransport(p, send, token)
    assert t.read_only is True and not any(hasattr(t, verb) for verb in ("create", "update", "delete", "patch", "put", "write"))
    assert t.fetch("storage.googleapis.com/Bucket", None).status == "unsupported" and send.seen == []      # not in the profile: nothing sent
    page = t.fetch("compute.googleapis.com/Instance", None)
    assert page.records == [{"name": "a"}] and page.next_cursor == "t2"
    request = send.seen[0]
    assert request.method == "GET" and request.timeout_s == 20.0 and request.headers["Authorization"] == "Bearer not-a-real-token"
    assert request.url == "https://cloudasset.googleapis.com/v1/projects/freight-demo/assets?assetTypes=compute.googleapis.com%2FInstance&contentType=RESOURCE&pageSize=100"
    throttled = t.fetch("compute.googleapis.com/Instance", "t2")
    assert (throttled.status, throttled.retry_after_s) == ("throttled", 7.0) and "pageToken=t2" in send.seen[1].url
    assert t.fetch("compute.googleapis.com/Instance", "t2").detail == "timed out"
    assert t.fetch("compute.googleapis.com/Instance", "t2").detail == "transport error: ConnectionError"
    exhausted = t.fetch("compute.googleapis.com/Instance", "t2")
    assert exhausted.status == "error" and "budget" in exhausted.detail and len(send.seen) == 4            # the fifth request is never sent
    assert t.log == [{"method": "GET", "path": "/v1/projects/freight-demo/assets", "status": s} for s in (200, 429, "timeout", "ConnectionError")]
    assert "not-a-real-token" not in json.dumps(t.log)                                                     # the log has no header and no body


def test_status_codes_and_unexpected_shapes_are_classified():
    p = profile("gcp", "projects/x", ["k"], "cloudasset.googleapis.com")
    cases = ((Response(401), "access_denied"), (Response(403), "access_denied"), (Response(500), "error"), (Response(410), "error"),
             (Response(503, {"retry-after": "3"}), "throttled"), (Response(503), "error"), (Response(200, {}, {"assets": "many"}), "error"),
             (Response(200, {}, ["not", "an", "object"]), "error"), (Response(200, {}, {}), "ok"))
    for answer, status in cases:
        page = live.GcpAssetInventoryTransport(p, Fake(answer), token).fetch("k", None)
        assert page.status == status, (answer.status, answer.body, page.detail)
    huge = live.GcpAssetInventoryTransport(p, Fake(Response(429, {"Retry-After": "86400"})), token).fetch("k", None)
    assert huge.retry_after_s == live.MAX_RETRY_AFTER_S                                                    # a source cannot park the scan for a day


# ------------------------------------------------------------------------------------------ providers
def test_azure_resource_graph_pages_by_skip_token_and_reads_its_quota_header():
    kind = "microsoft.compute/virtualmachines"
    p = profile("azure", "00000000-0000-0000-0000-0000000000a1", [kind, "microsoft.resources/subscriptions"], "management.azure.com", page_size=2)
    send = Fake(Response(200, {}, {"data": [{"id": "/a"}, {"id": "/b"}], "$skipToken": "next", "resultTruncated": "false", "count": 2, "totalRecords": 3}),
                Response(200, {}, {"data": [{"id": "/c"}], "resultTruncated": "false"}),
                Response(400, {"x-ms-user-quota-resets-after": "00:00:05"}, {"error": {"code": "RateLimiting", "message": "slow down"}}),
                Response(200, {}, {"data": [{"id": "/a"}], "resultTruncated": "true"}),
                Response(200, {}, {"data": []}))
    t = live.AzureResourceGraphTransport(p, send, token)
    first = t.fetch(kind, None)
    assert [r["id"] for r in first.records] == ["/a", "/b"] and first.next_cursor == "next"
    request = send.seen[0]
    assert request.method == "POST" and request.url == "https://management.azure.com/providers/Microsoft.ResourceGraph/resources?api-version=2024-04-01"
    assert request.body == {"subscriptions": ["00000000-0000-0000-0000-0000000000a1"], "options": {"$top": 2, "resultFormat": "objectArray"},
                            "query": f"resources | where type =~ '{kind}' | order by id asc"}
    last = t.fetch(kind, "next")
    assert send.seen[1].body["options"]["$skipToken"] == "next" and last.next_cursor is None and len(last.records) == 1
    limited = t.fetch(kind, None)
    assert (limited.status, limited.retry_after_s) == ("throttled", 5.0)                                   # named by its error code
    truncated = t.fetch(kind, None)
    assert truncated.status == "error" and "truncated" in truncated.detail                                 # never taken for a complete list
    t.fetch("microsoft.resources/subscriptions", None)
    assert send.seen[4].body["query"].startswith("resourcecontainers | where type =~ 'microsoft.resources/subscriptions'")
    with pytest.raises(LiveRefused):
        live.AzureResourceGraphTransport(profile("azure", "s", ["x' | project secret"], "management.azure.com"), Fake(), token).fetch("x' | project secret", None)


def test_kubernetes_lists_in_chunks_inside_one_namespace_and_never_lists_secrets():
    p = profile("kubernetes", "freight-cluster/booking", ["Deployment", "Secret", "ConfigMap", "Node", "CronJob"], "10.0.0.1:6443", page_size=50)
    send = Fake(Response(200, {}, {"apiVersion": "apps/v1", "metadata": {"continue": "c2", "resourceVersion": "8841", "remainingItemCount": 1},
                                   "items": [{"metadata": {"name": "api", "namespace": "booking"}}]}),
                Response(200, {}, {"apiVersion": "apps/v1", "metadata": {"continue": "", "resourceVersion": "8841"}, "items": [{"metadata": {"name": "worker"}}]}),
                Response(410, {}, {"reason": "Expired"}),
                Response(200, {}, {"apiVersion": "v1", "metadata": {}, "items": []}))
    t = live.KubernetesListTransport(p, send, token)
    for kind in ("Secret", "ConfigMap", "CronJob"):
        refused = t.fetch(kind, None)
        assert refused.status == "unsupported", kind
    assert send.seen == []                                                                                 # refused before any request exists
    first = t.fetch("Deployment", None)
    assert send.seen[0].url == "https://10.0.0.1:6443/apis/apps/v1/namespaces/booking/deployments?limit=50"
    assert first.records == [{"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": "api", "namespace": "booking"}}] and first.next_cursor == "c2"
    second = t.fetch("Deployment", "c2")
    assert send.seen[1].url.endswith("limit=50&continue=c2") and second.next_cursor is None
    assert t.resource_versions == {"Deployment": "8841"}                                                   # where a watch could start
    expired = t.fetch("Deployment", "c2")
    assert expired.status == "error" and "expired" in expired.detail
    t.fetch("Node", None)
    assert send.seen[3].url == "https://10.0.0.1:6443/api/v1/nodes?limit=50"                               # cluster-scoped: no namespace in the path


class SdkError(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}


class ConfigClient:
    def __init__(self, listings, unprocessed_once=False, fail=None):
        self.listings, self.unprocessed_once, self.fail, self.calls = list(listings), unprocessed_once, fail, []

    def list_discovered_resources(self, **arguments):
        self.calls.append(("list", arguments))
        if self.fail:
            raise SdkError(self.fail)
        return self.listings.pop(0)

    def batch_get_resource_config(self, resourceKeys):
        self.calls.append(("batch", resourceKeys))
        if self.unprocessed_once:
            self.unprocessed_once = False
            return {"baseConfigurationItems": [{"resourceId": k["resourceId"]} for k in resourceKeys[:1]], "unprocessedResourceKeys": resourceKeys[1:]}
        return {"baseConfigurationItems": [{"resourceId": k["resourceId"]} for k in resourceKeys], "unprocessedResourceKeys": []}


def test_aws_config_lists_then_reads_items_and_asks_again_for_unprocessed_keys():
    kind = "AWS::EC2::Instance"
    p = profile("aws", "111111111111/us-east-1", [kind], "config.us-east-1.amazonaws.com", page_size=500)
    ids = [{"resourceType": kind, "resourceId": f"i-{n}", "resourceName": "ignored"} for n in range(3)]
    client = ConfigClient([{"resourceIdentifiers": ids, "nextToken": "n2"}, {"resourceIdentifiers": []}], unprocessed_once=True)
    t = live.AwsConfigTransport(p, client)
    page = t.fetch(kind, None)
    assert [r["resourceId"] for r in page.records] == ["i-0", "i-1", "i-2"] and page.next_cursor == "n2"
    assert client.calls[0] == ("list", {"resourceType": kind, "limit": 100, "includeDeletedResources": False})    # the documented maximum, not 500
    assert [len(keys) for name, keys in client.calls[1:]] == [3, 2] and set(client.calls[1][1][0]) == {"resourceType", "resourceId"}
    end = t.fetch(kind, "n2")
    assert client.calls[3] == ("list", {"resourceType": kind, "limit": 100, "includeDeletedResources": False, "nextToken": "n2"})
    assert end.records == [] and end.next_cursor is None
    assert t.fetch("AWS::S3::Bucket", None).status == "unsupported"
    for code, status in (("ThrottlingException", "throttled"), ("AccessDeniedException", "access_denied"), ("InvalidNextTokenException", "error"),
                         ("NoAvailableConfigurationRecorderException", "error")):
        assert live.AwsConfigTransport(p, ConfigClient([], fail=code)).fetch(kind, None).status == status, code
    tight = live.AwsConfigTransport(profile("aws", "a/r", [kind], "config.us-east-1.amazonaws.com", max_requests=1),
                                    ConfigClient([{"resourceIdentifiers": ids}]))
    assert "budget" in tight.fetch(kind, None).detail


def test_no_adapter_exists_for_a_provider_whose_response_shape_is_unverified():
    assert set(live.TRANSPORTS) == {"aws", "azure", "gcp", "kubernetes"}                                    # OCI: blocked, see docs/limitations.md


# ------------------------------------------------------------------------------------------ with the collector
def test_a_live_scan_that_ends_badly_never_retires_a_resource(demo_pipeline_with_azure):
    pipeline, ctx, pack, kind, scope, known = demo_pipeline_with_azure
    p = profile("azure", scope, [kind], "management.azure.com")
    waits = []
    for answers, coverage in (([Response(403)], "access_denied"), ([Response(500)], "failed"), ([TimeoutError()], "failed"),
                              ([Response(429, {"Retry-After": "9"})] * 5, "partial"),
                              ([Response(200, {}, {"data": [], "resultTruncated": "true"})], "failed")):
        collector = Collector(pipeline, pack, live.AzureResourceGraphTransport(p, Fake(*answers), token), sleep=waits.append)
        out = collector.collect(ctx, scope=scope, kinds=[kind], scan_id=f"live-{coverage}-{len(waits)}", observed_at="2026-01-01T10:30:00Z")
        assert out.coverage == {kind: coverage} and out.tombstoned == 0, (coverage, out.coverage)
    assert collector.transport._send.seen[0].body["subscriptions"] == ["00000000-0000-0000-0000-0000000000a1"]      # bare id, no store prefix
    assert waits and min(waits) >= 9.0                                                                      # never sooner than the source asked
    complete = Collector(pipeline, pack, live.AzureResourceGraphTransport(p, Fake(Response(200, {}, {"data": [], "resultTruncated": "false"})), token))
    out = complete.collect(ctx, scope=scope, kinds=[kind], scan_id="live-complete", observed_at="2026-01-01T10:31:00Z")
    assert out.coverage == {kind: "complete"} and out.tombstoned == known                                   # only a complete scan may retire


def test_the_profile_check_command_refuses_without_the_opt_in_and_never_sends(tmp_path):
    import os
    import subprocess
    import sys

    path = tmp_path / "profile.json"
    path.write_text(json.dumps({"provider": "oci", "scope": "ocid1.compartment.oc1..example", "kinds": ["instance"], "host": "query.us-ashburn-1.oci.oraclecloud.com",
                                "acknowledged_by": "owner@example.test", "expires_at": "2099-01-01T00:00:00Z"}))
    clean = {k: v for k, v in os.environ.items() if not k.startswith("ACI_")}

    def run(**env):
        return subprocess.run([sys.executable, "-m", "aci.cli.main", "live-check", "--profile", str(path)], env=clean | env, capture_output=True, text=True, timeout=60)
    off = run()
    assert off.returncode != 0 and "set ACI_LIVE_READ=1" in off.stderr
    on = run(ACI_LIVE_READ="1")
    report = json.loads(on.stdout)
    assert on.returncode == 0 and report["requests_sent"] == 0 and report["adapter"] is None and report["blocked"] == "no adapter for this provider"
