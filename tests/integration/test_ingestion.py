"""Ingestion guarantees: tenant isolation, idempotency, scans, provider packs, traces, billing, projection."""

import json

import pytest

from aci.connectors import billing, kubernetes, otel, terraform
from aci.connectors.collect import Collector, RecordedTransport
from aci.connectors.mapping import load_packs
from aci.connectors.registry import coverage
from aci.graph.rdf import to_rdf
from aci.graph.view import GraphView
from aci.ingestion.pipeline import IngestContext
from aci.store import metrics
from tests.conftest import A, B, Ids, T
from ucio.paths import fixtures_dir
from ucio.query import select
from ucio.validation import validate_two_phase


# ------------------------------------------------------------------ tenant isolation
def test_same_names_and_native_ids_in_two_tenants_never_join(demo, ids):
    rival = Ids(B, "222222222222/us-east-1")
    assert ids.booking != rival.booking and ids.booking_deploy != rival.booking_deploy  # same name / same UID, other tenant
    a, b = GraphView(demo.db, A, T("10:40")), GraphView(demo.db, B, T("10:40"))
    assert not set(a.nodes) & set(b.nodes)
    assert not {e["assertion_id"] for e in a.edges} & {e["assertion_id"] for e in b.edges}
    assert [n.label for n in b.find(cls="Microservice", label="Booking API")] == ["Booking API"] and a.find(label="Booking API")[0].id == ids.booking
    # no row anywhere relates an id of one tenant to the other tenant
    for table, cols in (("assertions", ("subject_id", "object_id")), ("projection_edges", ("subject_id", "object_id"))):
        for col in cols:
            leaked = demo.db.scalar(f"SELECT COUNT(*) FROM {table} x WHERE x.tenant_id = ? AND x.{col} IN "
                                    "(SELECT resource_id FROM resources WHERE tenant_id = ?)", (A, B))
            assert leaked == 0
    assert b.owner(rival.booking)["status"] == "unknown"  # tenant A's owner correction did not leak into tenant B


def test_payload_tenant_must_match_authenticated_tenant(loader):
    envelopes = json.loads((fixtures_dir() / "normalized/owner-0900.json").read_text())
    report = loader.pipeline.ingest(IngestContext(B, "tester"), envelopes)  # payload says demo-freight
    assert report.accepted == 0 and report.quarantine_reasons == {"tenant_mismatch": 1}
    assert loader.db.scalar("SELECT COUNT(*) FROM assertions") == 0
    diagnostics = loader.db.query("SELECT diagnostics FROM quarantine")[0]["diagnostics"]
    assert "team-dispatch" not in diagnostics  # quarantine keeps a reason, not the payload


def test_identity_decisions_cannot_cross_tenants(demo, ids):
    rival = Ids(B, "222222222222/us-east-1")
    with pytest.raises(ValueError):
        demo.pipeline.record_identity_decision(IngestContext(A, "tester"), decision="merge", subject_id=ids.bastion,
                                               other_id=rival.bastion, rationale="same name")


# ------------------------------------------------------------------ idempotency and conflicts
def test_same_event_id_with_different_content_is_flagged_not_applied(loader):
    ctx = IngestContext(A, "tester")
    loader.clock.set(T("09:00"))
    event = json.loads((fixtures_dir() / "normalized/owner-0900.json").read_text())[0]
    assert loader.pipeline.ingest(ctx, [event]).accepted == 1
    assert loader.pipeline.ingest(ctx, [dict(event, received_at=T("09:05"))]).duplicates == 1  # a retry is the same event
    tampered = json.loads(json.dumps(event))
    tampered["attributes"]["object"]["native_id"] = "team-booking-core"
    report = loader.pipeline.ingest(ctx, [tampered])
    assert report.conflicts == 1 and report.accepted == 0
    assert loader.db.scalar("SELECT COUNT(*) FROM event_conflicts") == 1
    assert loader.db.scalar("SELECT COUNT(*) FROM assertions") == 1


def test_contradictory_sources_are_kept_and_reported(demo, ids):
    view = GraphView(demo.db, A, T("10:40"))
    dep = next(d for d in view.dependencies(ids.booking, "accept-booking") if d["provider"] == ids.orders)
    assert dep["contested"] and dep["claimed_strengths"] == {"fixture.catalog": "hard", "fixture.cmdb": "soft"}
    assert len(view.conflicts()) == 1 and view.conflicts()[0]["resolution"] is None
    assert GraphView(demo.db, A, T("09:05")).conflicts() == []  # not yet known at 09:05


def test_bad_envelopes_are_quarantined(loader):
    ctx = IngestContext(A, "tester", allowed_sources=("fixture.catalog",))
    good = json.loads((fixtures_dir() / "normalized/owner-0900.json").read_text())[0]
    cases = {
        "schema_invalid": {**good, "unexpected": 1},
        "source_not_authorized": {**good, "source": "fixture.other"},
        "clock_skew_rejected": {**good, "observed_at": "2031-01-01T00:00:00Z"},
        "unknown_canonical_class": {**good, "canonical_class": "Spaceship"},
        "claim_invalid": {**good, "evidence_kind": "observed", "attributes": {**good["attributes"], "predicate": "dependsOn", "strength": "hard"}},
        "forbidden_kind": {**good, "operation": "upsert", "native_kind": "v1/Secret", "attributes": {"data": "x"}},
    }
    for reason, envelope in cases.items():
        report = loader.pipeline.ingest(ctx, [envelope])
        assert report.quarantine_reasons == {reason: 1}, reason
    assert loader.db.scalar("SELECT COUNT(*) FROM events") == 0


# ------------------------------------------------------------------ collection contract
def test_pagination_throttling_access_denied_and_unsupported(demo):
    step = demo.result["steps"][0]
    assert step["file"].endswith("aws/config-recording.json")
    assert step["coverage"]["AWS::EC2::Instance"] == "complete" and step["backoffs"] == [0.5]
    assert step["coverage"]["AWS::IAM::Role"] == "access_denied"
    row = demo.db.one("SELECT * FROM source_coverage WHERE tenant_id = ? AND native_kind = 'AWS::IAM::Role'", (A,))
    assert row["status"] == "access_denied" and row["last_complete_at"] is None and "AccessDenied" in row["detail"]


def _collector(loader, name):
    transport = RecordedTransport.from_file(fixtures_dir() / f"raw/aws/{name}.json")
    return Collector(loader.pipeline, load_packs()["aws"], transport), transport


def test_failed_or_partial_scan_never_deletes(loader, ids):
    loader.run(packs=["inventory"], tenants=[A], until=T("08:02"))
    ctx = IngestContext(A, "tester")
    loader.clock.set(T("09:45"))
    collector, _ = _collector(loader, "config-recording-failed")
    result = collector.collect(ctx, scope="111111111111/us-east-1", kinds=["AWS::EC2::Instance", "AWS::EC2::Subnet", "AWS::Glue::Job"],
                               scan_id="scan-failed", observed_at=T("09:45"))
    assert result.coverage == {"AWS::EC2::Instance": "failed", "AWS::EC2::Subnet": "failed", "AWS::Glue::Job": "unsupported"}
    assert result.tombstoned == 0
    view = GraphView(loader.db, A, T("09:50"))
    assert view.nodes[ids.bastion].present and view.nodes[ids.batch_old].present
    row = loader.db.one("SELECT * FROM source_coverage WHERE tenant_id = ? AND native_kind = 'AWS::EC2::Instance'", (A,))
    assert row["status"] == "failed" and row["last_complete_at"] == "2026-01-01T08:02:00.000000Z"  # last good scan is remembered


def test_interrupted_scan_resumes_from_its_cursor_without_reconciling(loader, ids):
    ctx = IngestContext(A, "tester")
    loader.clock.set(T("08:02"))
    collector, transport = _collector(loader, "config-recording")
    first = collector.collect(ctx, scope="111111111111/us-east-1", kinds=["AWS::EC2::Instance"], scan_id="s1", observed_at=T("08:00"),
                              stop_after_pages=1)
    assert first.coverage == {"AWS::EC2::Instance": "partial"} and first.tombstoned == 0
    assert loader.db.one("SELECT cursor FROM source_coverage WHERE native_kind = 'AWS::EC2::Instance'")["cursor"] == "page-2"
    second = collector.collect(ctx, scope="111111111111/us-east-1", kinds=["AWS::EC2::Instance"], scan_id="s1", observed_at=T("08:00"), resume=True)
    assert second.coverage == {"AWS::EC2::Instance": "complete"} and second.tombstoned == 0
    assert ("AWS::EC2::Instance", "page-2") in transport.calls and transport.calls.count(("AWS::EC2::Instance", None)) == 1
    view = GraphView(loader.db, A, T("08:05"))
    assert view.nodes[ids.bastion].present and view.nodes[ids.batch_old].present  # page 1 was not re-read, and was not deleted


def test_collector_refuses_a_transport_that_is_not_read_only(loader):
    class Writable:
        read_only = False
    with pytest.raises(ValueError):
        Collector(loader.pipeline, load_packs()["aws"], Writable())


# ------------------------------------------------------------------ provider packs
FAMILIES = {"VM", "Object storage", "Network", "Managed Kubernetes", "Function", "Relational service"}


def test_four_clouds_cover_six_families_and_map_to_canonical_classes(demo):
    rows = coverage()
    for provider in ("aws", "azure", "gcp", "oci"):
        assert FAMILIES <= {r["family"] for r in rows if r["provider"] == provider}, provider
    assert all(r["status"] in ("provisional", "type-verified", "not-in-docs") and r["fixture"] for r in rows)
    by = {r["native_kind"]: r["status"] for r in rows}
    assert by["compute.googleapis.com/Instance"] == "type-verified" and by["AWS::ElastiCache::CacheCluster"] == "type-verified"
    assert "not-in-docs" not in by.values() and by["microsoft.web/sites/functions"] == "provisional"
    assert all(s == "provisional" for k, s in by.items() if any(r["native_kind"] == k and r["provider"] == "oci" for r in rows))
    assert all(r["status"] == "type-verified" for r in rows if r["provider"] == "kubernetes")   # apiVersion strings and fields read in the API reference
    view = GraphView(demo.db, A, T("10:40"))
    by_provider = {}
    for node in view.nodes.values():
        by_provider.setdefault(node.provider, set()).add(node.cls)
    for provider in ("aws", "azure", "gcp", "oci"):
        assert {"VirtualMachine", "VirtualNetwork", "Cluster"} <= by_provider[provider], provider
    assert {"Deployment", "ReplicaSet", "Pod", "Service", "EndpointSlice", "Autoscaler", "Namespace", "Cluster"} <= by_provider["kubernetes"]
    assert view.unresolved == []


def test_unmapped_kind_is_preserved_as_a_typed_unknown(demo):
    view = GraphView(demo.db, A, T("10:40"))
    unknown = [n for n in view.nodes.values() if n.cls == "UnmappedResource"]
    assert [(n.native_kind, n.attrs) for n in unknown] == [("AWS::DynamoDB::Table", {})]
    assert demo.db.one("SELECT native_kind, seen FROM unmapped_kinds WHERE tenant_id = ?", (A,)) == {"native_kind": "AWS::DynamoDB::Table", "seen": 1}


def test_aws_api_form_and_delivered_form_map_to_the_same_resource():
    """AWS documents two shapes: delivered items (awsAccountId, object configuration) and the API (accountId, JSON string)."""
    aws = load_packs()["aws"]
    recording = json.loads((fixtures_dir() / "raw/aws/config-recording.json").read_text())
    delivered = recording["kinds"]["AWS::EC2::Instance"]["pages"][0]["records"][0]
    api_form = {k: v for k, v in delivered.items() if k != "awsAccountId"}
    api_form["accountId"] = delivered["awsAccountId"]
    api_form["configuration"] = json.dumps(delivered["configuration"])
    kw = {"tenant_id": A, "source_scope": "s", "default_observed_at": "2026-01-01T08:00:00Z"}
    assert aws.map(api_form, **kw) == aws.map(delivered, **kw)
    assert isinstance(api_form["configuration"], str)  # the caller's record is not modified
    broken = {**api_form, "configuration": "{not json"}
    subject = aws.map(broken, **kw)[-1]
    assert subject["identity"] == aws.map(delivered, **kw)[-1]["identity"] and subject["attributes"]["state"] is None


def test_a_field_that_should_exist_but_is_missing_is_stored_as_unknown(loader, ids):
    """`null: unknown` in a pack: the attribute is recorded as an explicit null, not dropped and not guessed."""
    loader.run(packs=["inventory"], tenants=[A], until=T("08:02"))
    recording = json.loads((fixtures_dir() / "raw/aws/config-recording.json").read_text())
    record = dict(recording["kinds"]["AWS::EC2::Instance"]["pages"][0]["records"][0])
    record["configuration"] = {k: v for k, v in record["configuration"].items() if k != "state"}
    record["configurationItemCaptureTime"] = T("09:00")
    envelopes = load_packs()["aws"].map(record, tenant_id=A, source_scope="111111111111/us-east-1", default_observed_at=T("09:00"))
    assert envelopes[-1]["attributes"]["state"] is None and "instance_type" in envelopes[-1]["attributes"]
    loader.clock.set(T("09:00"))
    report = loader.pipeline.ingest(IngestContext(A, "tester"), envelopes)
    assert report.accepted and not report.quarantined
    node = GraphView(loader.db, A, T("09:05")).nodes[ids.bastion]
    assert "state" in node.attrs and node.attrs["state"] is None and node.present


def test_kinds_the_inventory_sources_do_not_list_come_from_their_own_apis(demo, ids):
    """AWS Config has no ElastiCache type; Resource Graph lists neither blob containers nor site functions."""
    packs = load_packs()
    assert "AWS::ElastiCache::CacheCluster" not in packs["aws"].kinds and "microsoft.web/sites/functions" not in packs["azure"].kinds
    view = GraphView(demo.db, A, T("10:40"))
    cache = view.nodes[ids.cache]                      # same identity as before: account and region come from the scan scope
    assert cache.present and cache.attrs["engine"] == "redis" and cache.attrs["status"] == "available" and [s["source"] for s in cache.sources] == ["fixture.aws.elasticache"]
    assert {view.nodes[e["object_id"]].cls for e in view.out_edges(cache.id)} >= {"Account", "Region"}
    record = {"CacheClusterId": "c1", "Engine": "redis"}
    kw = {"tenant_id": A, "default_observed_at": T("08:00")}
    subject = packs["aws-elasticache"].map(record, source_scope="111111111111/us-east-1", **kw)[-1]
    assert subject["identity"]["scope"] == "111111111111/us-east-1" and subject["attributes"]["status"] is None
    with pytest.raises(ValueError):
        packs["aws-elasticache"].map(record, source_scope="111111111111", **kw)   # a scope without a region cannot place the cluster
    for cls, parent in (("Bucket", "StorageAccount"), ("Function", None)):
        node = next(n for n in view.nodes.values() if n.provider == "azure" and n.cls == cls)
        targets = {view.nodes[e["object_id"]].native_kind for e in view.out_edges(node.id)}
        assert [s["source"] for s in node.sources] == ["fixture.azure.arm"] and "microsoft.resources/subscriptions" in targets   # subscription from the resource ID
        assert "azure/Region" not in targets            # these list operations return no location; none is invented
        assert any(k in targets for k in ("microsoft.storage/storageaccounts", "microsoft.web/sites")) and parent != ""


def test_google_project_state_is_read_under_either_documented_name():
    """Resource Manager v1 calls it lifecycleState, v3 calls it state; the asset feed does not say which it follows."""
    gcp = load_packs()["gcp"]
    base = {"assetType": "cloudresourcemanager.googleapis.com/Project", "name": "//cloudresourcemanager.googleapis.com/projects/1"}
    kw = {"tenant_id": A, "source_scope": "s", "default_observed_at": T("08:00")}
    state = lambda data: gcp.map({**base, "resource": {"data": data}}, **kw)[-1]["attributes"]["state"]  # noqa: E731
    assert state({"lifecycleState": "ACTIVE"}) == "ACTIVE" and state({"state": "DELETE_REQUESTED"}) == "DELETE_REQUESTED"
    assert state({"lifecycleState": "ACTIVE", "state": "OTHER"}) == "ACTIVE" and state({}) is None


def test_oci_kinds_match_in_any_casing_and_keep_one_identity():
    """The OCI docs list type names in lowercase and do not settle the casing of returned values."""
    packs = load_packs()
    oci = packs["oci"]
    assert oci.native_kind({"resourceType": "instance"}) == oci.native_kind({"resourceType": "INSTANCE"}) == "Instance"
    assert oci.native_kind({"resourceType": "functionsfunction"}) == "FunctionsFunction"
    assert oci.native_kind({"resourceType": "somethingelse"}) == "somethingelse"  # unknown kinds stay as received
    assert packs["aws"].native_kind({"resourceType": "AWS::EC2::INSTANCE"}) == "AWS::EC2::Instance"  # AWS examples use both casings
    assert packs["gcp"].native_kind({"assetType": "COMPUTE.googleapis.com/instance"}) == "COMPUTE.googleapis.com/instance"  # exact elsewhere


def test_azure_ids_are_case_insensitive_and_shared_vpc_keeps_its_project(demo):
    view = GraphView(demo.db, A, T("10:40"))
    vm = next(n for n in view.nodes.values() if n.provider == "azure" and n.cls == "VirtualMachine")
    assert view.out_edges(vm.id)  # .../virtualMachines/Bastion resolved its scope links despite mixed case
    gcp_vm = next(n for n in view.nodes.values() if n.provider == "gcp" and n.cls == "VirtualMachine")
    network = next(e["object_id"] for e in view.out_edges(gcp_vm.id) if view.nodes[e["object_id"]].cls == "VirtualNetwork")
    scopes = {view.nodes[e["object_id"]].attrs.get("display_name") or view.nodes[e["object_id"]].id for e in view.out_edges(network, "inScope")}
    vm_scopes = {view.nodes[e["object_id"]].attrs.get("display_name") or view.nodes[e["object_id"]].id for e in view.out_edges(gcp_vm.id, "inScope")}
    assert scopes and vm_scopes and scopes != vm_scopes  # the network lives in the host project


def test_kubernetes_identity_is_uid_and_secrets_are_refused(demo, ids):
    view = GraphView(demo.db, A, T("10:40"))
    deploy = view.nodes[ids.booking_deploy]
    assert deploy.attrs["spec_replicas"] == 4 and deploy.attrs["ready_replicas"] == 4 and deploy.attrs["cpu_request_millicores"] == 500
    assert "ops-note" not in json.dumps(deploy.attrs)  # free-text labels are not stored
    replica_sets = [e["subject_id"] for e in view.in_edges(deploy.id, "partOf")]
    assert len(replica_sets) == 1 and len(view.in_edges(replica_sets[0], "partOf")) == 4
    step = next(s for s in demo.result["steps"] if s["kind"] == "kubernetes")
    assert step["stats"]["refused_secrets"] == 1 and step["stats"]["skipped_kinds"] == {"v1/ConfigMap": 1}
    # a re-created Deployment with the same name is a different resource
    doc = json.loads((fixtures_dir() / "raw/kubernetes/freight-cluster.json").read_text())
    clone = json.loads(json.dumps(next(o for o in doc["objects"] if o["kind"] == "Deployment" and o["metadata"]["name"] == "booking-api")))
    clone["metadata"]["uid"] = "00000000-0000-4000-8000-00000000ffff"
    envelopes, _ = kubernetes.map_objects([clone], tenant_id=A, cluster_uid=doc["cluster"]["uid"], cluster_name="x", observed_at=T("11:00"))
    assert envelopes[1]["native_id"] != deploy.id and envelopes[1]["attributes"]["name"] == "booking-api"
    assert kubernetes.map_objects([{"apiVersion": "v1", "kind": "Secret", "metadata": {"uid": "u", "name": "s"}, "data": {"k": "v"}}],
                                  tenant_id=A, cluster_uid="c", cluster_name="x", observed_at=T("11:00"))[0][1:] == []


def test_logical_service_links_to_its_deployment_by_declared_claim(demo, ids):
    view = GraphView(demo.db, A, T("10:40"))
    realized = view.out_edges(ids.booking, "realizedBy")
    assert [e["object_id"] for e in realized] == [ids.booking_deploy] and realized[0]["evidence_kind"] == "declared"
    managed = view.out_edges(ids.k8s("apps/v1/Deployment", "00000000-0000-4000-8000-000000000200"), "managedBy")
    assert len(managed) == 1 and view.nodes[managed[0]["object_id"]].cls == "Autoscaler"   # gateway has an HPA
    assert view.out_edges(ids.booking_deploy, "managedBy") == []                           # booking-api has none


# ------------------------------------------------------------------ traces, desired state, billing, metrics
def test_trace_calls_are_window_scoped_and_never_become_dependencies(demo, ids):
    analytics = ids.cat("Microservice", "analytics")
    during, after = GraphView(demo.db, A, T("10:10"), T("10:40")), GraphView(demo.db, A, T("10:20"), T("10:40"))
    assert len(during.out_edges(ids.booking, "calls")) == 4 and after.out_edges(ids.booking, "calls") == []
    assert GraphView(demo.db, A, T("10:10"), T("10:12")).out_edges(ids.booking, "calls") == []  # not yet ingested at 10:12
    candidates = during.out_edges(ids.booking, "candidateDependsOn")
    assert [c["object_id"] for c in candidates] == [analytics]
    c = candidates[0]
    assert c["evidence_kind"] == "inferred" and c["value"]["review_status"] == "awaiting-review" and c["value"]["premises"]
    assert analytics not in {d["provider"] for d in during.dependencies(ids.booking)}
    assert during.evaluate(ids.booking, "accept-booking", {analytics})["state"] == "Operational"
    stats = next(s for s in demo.result["steps"] if s["kind"] == "otel")["stats"]
    assert stats["unresolved_peers"] == {"address-only peer": 5}  # never resolved by address


def test_spans_outside_resolution_are_counted_not_guessed():
    doc = json.loads((fixtures_dir() / "raw/otel/spans.json").read_text())
    doc["resolution"].pop("analytics")
    envelopes, stats = otel.map_spans(doc, tenant_id=A)
    assert len(envelopes) == 6 and stats["unresolved_peers"]["unknown service identifier"] == 6


def test_current_and_deprecated_peer_attribute_names_give_the_same_claim():
    doc = json.loads((fixtures_dir() / "raw/otel/spans.json").read_text())
    before, _ = otel.map_spans(doc, tenant_id=A)
    renamed = json.loads(json.dumps(doc))
    for i, span in enumerate(s for s in renamed["spans"] if "peer.service" in s["attributes"]):
        name = span["attributes"].pop("peer.service")
        span["attributes"]["server.service.name" if i % 2 else "service.peer.name"] = name
    after, stats = otel.map_spans(renamed, tenant_id=A)
    assert after == before and set(stats["peer_attributes"]) == {"server.service.name", "service.peer.name"}
    # both names present and equal is fine; present and different is counted and never resolved
    clash = json.loads(json.dumps(doc))
    first = next(s for s in clash["spans"] if "peer.service" in s["attributes"])
    other = next(k for k in clash["resolution"] if k not in (first["attributes"]["peer.service"], first["attributes"]["service.name"]))
    first["attributes"]["server.service.name"] = other
    _, stats = otel.map_spans(clash, tenant_id=A)
    assert stats["unresolved_peers"]["conflicting peer attributes"] == 1
    first["attributes"]["server.service.name"] = first["attributes"]["peer.service"]
    same, stats = otel.map_spans(clash, tenant_id=A)
    assert same == before and "conflicting peer attributes" not in stats["unresolved_peers"]


def test_terraform_desired_state_is_separate_and_sensitive_values_are_dropped(demo, ids):
    view = GraphView(demo.db, A, T("10:40"))
    desired = [view.nodes[e["object_id"]] for e in view.out_edges(ids.k8s("apps/v1/Deployment", "00000000-0000-4000-8000-000000000400"), "governedBy")]
    assert desired[0].cls == "DesiredConfiguration" and desired[0].attrs["desired_replicas"] == 3
    worker = view.nodes[ids.k8s("apps/v1/Deployment", "00000000-0000-4000-8000-000000000400")]
    assert worker.attrs["spec_replicas"] == 2  # observed state is not overwritten by desired state
    plan = json.loads((fixtures_dir() / "raw/terraform/plan-redacted.json").read_text())
    assert "must-never-be-stored" not in json.dumps(terraform.map_plan(plan, tenant_id=A)[0])
    with pytest.raises(terraform.UnreviewedPlan):
        terraform.map_plan({**plan, "reviewed_by": None}, tenant_id=A)


def test_billing_requires_currency_and_never_guesses_allocation(demo, ids):
    step = next(s for s in demo.result["steps"] if s["kind"] == "billing")
    assert step["rejected"] == [{"charge": "charge-010", "reason": "missing or invalid BillingCurrency"}]
    assert step["report"]["quarantine_reasons"] == {"charge_invalid": 1}
    view = GraphView(demo.db, A, T("10:40"))
    charges = view.find(cls="Charge")
    assert len(charges) == 9
    attributed = [c for c in charges if view.out_edges(c.id, "attributedTo")]
    assert len(attributed) == 7 and {c.attrs["allocation"] for c in charges if c not in attributed} == {"unallocated"}
    assert [c.attrs["billed_cost"] for c in charges if view.out_edges(c.id, "attributedTo") and view.out_edges(c.id, "attributedTo")[0]["object_id"] == ids.orders] == ["0.9200"]
    assert {c.attrs["billing_currency"] for c in charges} == {"USD", "EUR"}
    _, rejected, _ = billing.map_charges("BilledCost,BillingCurrency,ChargePeriodStart,ChargePeriodEnd,x_ChargeId\nabc,USD,2026-01-01T09:00:00Z,2026-01-01T10:00:00Z,c1\n", tenant_id=A)
    assert rejected[0]["reason"] == "BilledCost is not a decimal"


def test_metrics_stay_outside_the_graph_and_report_staleness(demo, ids):
    fresh = {f["name"]: f for f in metrics.freshness(demo.db, A, T("10:40"))}
    assert fresh["cache.hit_ratio"]["stale"] and fresh["cache.hit_ratio"]["age_seconds"] > 4000
    assert not fresh["http.server.request.rate"]["stale"] and fresh["http.server.request.rate"]["unit"] == "1/s"
    assert demo.db.scalar("SELECT COUNT(*) FROM assertions WHERE predicate LIKE '%rate%'") == 0
    assert metrics.list_series(demo.db, B) == []
    with pytest.raises(ValueError):
        metrics.put_series(demo.db, tenant_id="x", resource_id="r", name="n", unit="", source="s", origin="synthetic", points=[], received_at=T("10:40"))


# ------------------------------------------------------------------ dependency evaluation
def test_dependency_semantics_hard_soft_fallback_and_groups(demo, ids):
    view = GraphView(demo.db, A, T("10:40"))
    state = lambda unavailable: {c["label"]: c["state"] for c in view.impact(unavailable)}  # noqa: E731
    assert state(set()) == {"Accept freight bookings": "Operational", "Confirm freight bookings": "Operational"}
    assert state({ids.orders}) == {"Accept freight bookings": "Unavailable", "Confirm freight bookings": "Unavailable"}
    assert state({ids.cache}) == {"Accept freight bookings": "Degraded", "Confirm freight bookings": "Operational"}
    assert state({ids.queue}) == {"Accept freight bookings": "Operational", "Confirm freight bookings": "Unavailable"}  # condition-scoped
    soft = view.evaluate(ids.booking, "accept-booking", {ids.cache})
    assert "falls back to orders-db" in soft["reasons"][0] and "NOT verified" in soft["reasons"][0] and soft["evidence"]
    assert view.evaluate(ids.booking, "accept-booking", {ids.cache, ids.orders})["state"] == "Unavailable"
    reader = ids.cat("Microservice", "rate-reader")
    assert view.evaluate(reader, "read-rates", {ids.replica_a})["state"] == "Operational"      # ANY of two
    assert view.evaluate(reader, "read-rates", {ids.replica_a, ids.replica_b})["state"] == "Unavailable"
    assert view.evaluate(ids.cat("Microservice", "nonexistent"), "x")["state"] == "ImpactUnknown"


# ------------------------------------------------------------------ projections
def test_projection_lags_catches_up_and_rebuilds_identically(loader):
    loader.run(packs=["inventory"], tenants=[A])
    assert loader.projector.verify()["consistent"]
    loader.clock.set(T("08:10"))
    loader.pipeline.ingest(IngestContext(A, "tester"), json.loads((fixtures_dir() / "normalized/catalog.json").read_text()))
    lag = loader.projector.lag()
    assert lag["pending"] > 0 and not loader.projector.verify()["consistent"]  # the read model is behind, and says so
    assert loader.projector.run() == lag["pending"] and loader.projector.verify()["consistent"]
    digest = loader.projector.digest()
    loader.db.execute("DELETE FROM projection_edges WHERE predicate = 'dependsOn'")  # simulate a damaged projection
    assert not loader.projector.verify()["consistent"]
    assert loader.projector.rebuild()["digest"] == digest and loader.projector.verify()["consistent"]


def test_rdf_slice_of_each_tenant_conforms_and_answers_sparql(demo, ids):
    for tenant in (A, B):
        graph = to_rdf(GraphView(demo.db, tenant, T("10:40")))
        report, _ = validate_two_phase(graph)
        assert report.conforms, report.violations[:3]
    graph = to_rdf(GraphView(demo.db, A, T("10:40")))
    rows = select(graph, """PREFIX u: <https://example.org/ucio/core/>
        SELECT ?provider ?strength ?source WHERE { ?a a u:DependencyAssertion ; u:consumer ?c ; u:provider ?provider ;
            u:strength ?strength ; u:evidenceKind u:Declared ; u:condition "accept-booking" ; u:source ?source .
            ?provider a u:DatabaseInstance . ?c u:resourceId ?id } ORDER BY ?source""", {"id": ids.booking})
    assert [(r["provider"].rsplit("/", 1)[-1], r["strength"].rsplit("/", 1)[-1]) for r in rows] == [(ids.orders, "Hard"), (ids.orders, "Soft")]
    during = to_rdf(GraphView(demo.db, A, T("10:10"), T("10:40")))  # the candidate is valid only for its trace window
    assert validate_two_phase(during)[0].conforms
    inferred = select(during, "PREFIX u: <https://example.org/ucio/core/> SELECT ?a WHERE { ?a u:evidenceKind u:Inferred ; u:ruleVersion ?v ; u:premise ?p }")
    assert len(inferred) == 1


def test_the_precision_the_source_wrote_is_kept_beside_the_normalised_instant(loader):
    from aci.ingestion.envelope import Envelope, source_time

    ctx = IngestContext(A, "tester")
    loader.clock.set(T("09:00"))
    event = json.loads((fixtures_dir() / "normalized/owner-0900.json").read_text())[0]
    sent = dict(event, observed_at="2026-01-01T10:30:00.250+02:00")           # milliseconds, local offset
    assert loader.pipeline.ingest(ctx, [sent]).accepted == 1
    row = loader.db.one("SELECT observed_at, envelope FROM events WHERE event_id = ?", (event["event_id"],))
    stored = json.loads(row["envelope"])
    assert row["observed_at"] == stored["observed_at"] == "2026-01-01T08:30:00.250000Z"     # storage form: UTC, six digits
    assert stored["observed_at_source"] == {"text": "2026-01-01T10:30:00.250+02:00", "precision": "millisecond", "fraction_digits": 3,
                                            "utc_offset": "+02:00", "truncated_in_storage": False}
    # the same instant written another way is the same event, not a conflict
    again = loader.pipeline.ingest(ctx, [dict(event, observed_at="2026-01-01T08:30:00.25Z")])
    assert again.duplicates == 1 and again.conflicts == 0
    # reading the stored envelope back keeps the original text; a caller cannot attach a description of another instant
    assert Envelope(**stored).observed_at_source["text"] == "2026-01-01T10:30:00.250+02:00"
    forged = Envelope(**dict(stored, observed_at_source={"text": "1999-01-01T00:00:00Z", "precision": "second"}))
    assert forged.observed_at_source["text"] == stored["observed_at"] and forged.observed_at_source["precision"] == "microsecond"
    # finer than storage can hold is said to be truncated; coarser is not padded into false precision
    assert source_time("2026-01-01T08:30:00.123456789Z")["truncated_in_storage"] is True
    assert source_time("2026-01-01T08:30Z")["precision"] == "minute" and source_time("2026-01-01T08:30:00Z")["precision"] == "second"


SERVICE_PACKS = {"aws-identity": {"AWS::IAM::Role": "Role", "AWS::IAM::User": "Principal"}, "aws-monitoring": {"AWS::CloudWatch::Alarm": "AlertRule"},
                 "aws-keys": {"AWS::KMS::Key": "EncryptionKey"}, "aws-dns": {"AWS::Route53::HostedZone": "DNSService"},
                 "aws-analytics": {"AWS::Glue::Job": "Job"}, "aws-ai": {"AWS::SageMaker::Model": "Model"}}


def test_service_packs_for_identity_monitoring_keys_dns_analytics_and_ai(loader):
    """Six separate packs. Each maps a documented type to a class that means what the resource is, and reads nothing
    from inside `configuration`: the recordings carry a secret-looking field there that must never be stored."""
    from ucio.vocab import terms

    packs, classes = load_packs(), {t.name for t in terms() if t.kind == "class"}
    ctx = IngestContext(A, "tester")
    loader.clock.set(T("08:05"))
    for name, expected in SERVICE_PACKS.items():
        pack = packs[name]
        assert {k: s["canonical_class"] for k, s in pack.kinds.items()} == expected and set(expected.values()) <= classes
        assert all(row["status"] == "type-verified" and row["provenance"] for row in pack.coverage())
        transport = RecordedTransport.from_file(fixtures_dir() / f"raw/aws/{name}-recording.json")
        scope = json.loads((fixtures_dir() / f"raw/aws/{name}-recording.json").read_text())["scope"]
        result = Collector(loader.pipeline, pack, transport).collect(ctx, scope=scope, kinds=sorted(expected), scan_id=f"scan-{name}", observed_at=T("08:05"))
        assert result.coverage == dict.fromkeys(expected, "complete"), (name, result.coverage)
    view = GraphView(loader.db, A, T("08:10"))
    by_class = {}
    for node in view.nodes.values():
        by_class.setdefault(node.cls, []).append(node)
    for expected in SERVICE_PACKS.values():
        for cls in expected.values():
            assert len(by_class[cls]) == 1, cls
    key = by_class["EncryptionKey"][0]
    assert key.attrs.get("display_name") is None                       # the recording gives the key no name: none is invented
    assert by_class["Role"][0].attrs["display_name"] == "booking-api-task-role"
    stored = " ".join(r["envelope"] for r in loader.db.query("SELECT envelope FROM events WHERE tenant_id = ?", (A,)))
    assert "never-mapped" not in stored and "secretLookingField" not in stored and '"team"' not in stored
    # account-wide services are placed in the account and in no region; regional ones in both
    def targets(node, predicate):
        return {view.nodes[e["object_id"]].cls for e in view.edges
                if e["subject_id"] == node.id and e["predicate"] == predicate and e["object_id"] in view.nodes}
    assert targets(by_class["Role"][0], "inScope") == {"Account"} and targets(by_class["Role"][0], "locatedIn") == set()
    assert targets(by_class["DNSService"][0], "locatedIn") == set()
    assert targets(by_class["AlertRule"][0], "locatedIn") == {"Region"} and targets(key, "inScope") == {"Account"}
    assert not GraphView(loader.db, B, T("08:10")).nodes                # nothing of this reached the other tenant


OTHER_PROVIDER_PACKS = {
    "gcp": {"gcp-identity": {"iam.googleapis.com/ServiceAccount": "Principal"}, "gcp-monitoring": {"monitoring.googleapis.com/AlertPolicy": "AlertRule"},
            "gcp-keys": {"cloudkms.googleapis.com/CryptoKey": "EncryptionKey"}, "gcp-dns": {"dns.googleapis.com/ManagedZone": "DNSService"},
            "gcp-analytics": {"bigquery.googleapis.com/Dataset": "Dataset"}, "gcp-ai": {"aiplatform.googleapis.com/Endpoint": "InferenceEndpoint"}},
    "azure": {"azure-identity": {"microsoft.managedidentity/userassignedidentities": "Principal"}, "azure-monitoring": {"microsoft.insights/metricalerts": "AlertRule"},
              "azure-dns": {"microsoft.network/dnszones": "DNSService"}, "azure-analytics": {"microsoft.synapse/workspaces/sqlpools": "Warehouse"},
              "azure-ai": {"microsoft.machinelearningservices/workspaces/onlineendpoints": "InferenceEndpoint"}},
    "oci": {"oci-identity": {"user": "Principal"}, "oci-monitoring": {"alarm": "AlertRule"}, "oci-keys": {"key": "EncryptionKey"},
            "oci-analytics": {"application": "Job"}, "oci-ai": {"datasciencemodeldeployment": "InferenceEndpoint"}}}


@pytest.mark.parametrize("provider", sorted(OTHER_PROVIDER_PACKS))
def test_service_packs_for_google_cloud_azure_and_oci(loader, provider):
    """The same split as the AWS packs. Each reads only fields the base pack of that provider already relies on and
    nothing from inside the provider's free-form body, which carries a secret-looking field in every recording."""
    from ucio.vocab import terms

    packs, classes = load_packs(), {t.name for t in terms() if t.kind == "class"}
    ctx = IngestContext(A, "tester")
    loader.clock.set(T("08:05"))
    wanted = OTHER_PROVIDER_PACKS[provider]
    for name, expected in wanted.items():
        pack = packs[name]
        assert pack.provider == provider and {k: s["canonical_class"] for k, s in pack.kinds.items()} == expected and set(expected.values()) <= classes
        assert all(row["status"] == ("provisional" if provider == "oci" else "type-verified") and row["provenance"] for row in pack.coverage())
        path = fixtures_dir() / f"raw/{provider}/{name}-recording.json"
        result = Collector(loader.pipeline, pack, RecordedTransport.from_file(path)).collect(
            ctx, scope=json.loads(path.read_text())["scope"], kinds=sorted(expected), scan_id=f"scan-{name}", observed_at=T("08:05"))
        assert result.coverage == dict.fromkeys(expected, "complete"), (name, result.coverage)
    view = GraphView(loader.db, A, T("08:10"))
    found = sorted(n.cls for n in view.nodes.values() if n.present and n.provider == provider and n.cls not in ("Region", "Subscription", "Project", "Compartment", "Tenancy"))
    assert found == sorted(c for expected in wanted.values() for c in expected.values())
    stored = " ".join(r["envelope"] for r in loader.db.query("SELECT envelope FROM events WHERE tenant_id = ?", (A,)))
    assert "never-mapped" not in stored and "secretLookingField" not in stored and '"team"' not in stored
    names = {n.cls: n.attrs.get("display_name") for n in view.nodes.values() if n.provider == provider}
    if provider == "gcp":
        assert names["EncryptionKey"] is None                             # no verified name field for these types: none is invented
    elif provider == "oci":
        assert names["EncryptionKey"] == "bookings-key" and names["AlertRule"] == "booking-p95-latency"
        assert not [n for n in packs if n.startswith("oci-dns")]           # no DNS type is on the documented list; no pack claims one
        assert "vaultsecret" not in {k.lower() for p in packs.values() for k in p.kinds}   # secrets are never an inventory kind
    else:
        assert names["AlertRule"] == "booking-p95-latency"
        zone = next(n for n in view.nodes.values() if n.cls == "DNSService")
        assert not [e for e in view.edges if e["subject_id"] == zone.id and e["predicate"] == "locatedIn"]   # 'global' is not a region
        assert "keyvault" not in " ".join(packs)                          # no Azure key type is on the documented list; no pack claims one
    assert not GraphView(loader.db, B, T("08:10")).nodes


def test_an_inferred_candidate_does_not_outlive_a_retracted_premise(loader, ids):
    loader.run()
    db, analytics = loader.db, ids.cat("Microservice", "analytics")
    before = GraphView(db, A, T("10:10"), T("10:40"))
    candidate = before.out_edges(ids.booking, "candidateDependsOn")[0]
    premise_id = candidate["value"]["premises"][0]
    premise = db.one("SELECT * FROM assertions WHERE tenant_id = ? AND assertion_id = ? AND recorded_to IS NULL", (A, premise_id))
    stored = json.loads(db.one("SELECT envelope FROM events WHERE tenant_id = ? AND seq = ?", (A, premise["event_seq"]))["envelope"])
    assert premise["object_id"] == analytics and json.loads(premise["value"])["retention_seconds"] == 86400   # how long the trace is kept
    # the source withdraws the observation from the start of its window
    loader.clock.set(T("10:50"))
    retraction = dict(stored, operation="retract", event_id="otel:withdrawn", observed_at=premise["valid_from"])
    retraction.pop("content_hash", None), retraction.pop("observed_at_source", None), retraction.pop("valid_to", None)
    report = loader.pipeline.ingest(IngestContext(A, "tester"), [retraction])
    assert report.accepted == 1, report
    after = GraphView(db, A, T("10:10"), T("10:50"))
    assert [e for e in after.out_edges(ids.booking, "calls") if e["object_id"] == analytics] == []
    assert after.out_edges(ids.booking, "candidateDependsOn") == []                    # the conclusion went with its premise
    earlier = GraphView(db, A, T("10:10"), T("10:40"))                                # what was believed before is still on record
    assert [e["assertion_id"] for e in earlier.out_edges(ids.booking, "candidateDependsOn")] == [candidate["assertion_id"]]
    from aci.graph.inference import run_call_candidates
    again = run_call_candidates(db, A, T("10:50"))                                    # and the rule does not bring it back
    assert again["candidates_created"] == 0 and GraphView(db, A, T("10:10"), T("10:50")).out_edges(ids.booking, "candidateDependsOn") == []


def test_a_name_taken_by_a_new_resource_after_deletion_is_reported_and_never_joined(loader):
    from aci.api import service
    loader.run()
    assert service.name_reuse(loader.db, A) == []                       # nothing in the recorded dataset reuses a name
    ctx = IngestContext(A, "tester")

    def pod(uid, at, operation="upsert"):
        return {"schema_version": "1.0.0", "event_id": f"reuse:{uid}:{operation}", "tenant_id": A, "source": "fixture.kubernetes",
                "source_scope": "cluster-reuse", "observed_at": at, "operation": operation, "native_kind": "v1/Pod", "native_id": uid,
                "identity": {"provider": "kubernetes", "scope": "cluster-reuse"}, "canonical_class": "Pod", "evidence_kind": "observed",
                "attributes": {} if operation == "delete" else {"name": "worker-0", "namespace": "batch", "ready": True}, "links": [],
                "mapping_version": "test"}

    loader.clock.set(T("11:30"))
    report = loader.pipeline.ingest(ctx, [pod("uid-old", T("11:00")), pod("uid-old", T("11:10"), "delete"), pod("uid-new", T("11:20"))])
    assert report.accepted == 3, report
    found = service.name_reuse(loader.db, A)
    assert len(found) == 1 and found[0]["name"] == "worker-0" and found[0]["namespace"] == "batch"
    assert found[0]["earlier"] != found[0]["later"] and found[0]["earlier_ended_at"].startswith("2026-01-01T11:10:00") and found[0]["later_began_at"].startswith("2026-01-01T11:20:00")
    view = GraphView(loader.db, A, T("11:25"), T("11:30"))
    assert found[0]["later"] in view.nodes and view.nodes[found[0]["later"]].present
    assert found[0]["earlier"] not in view.nodes or not view.nodes[found[0]["earlier"]].present      # the old one is gone, not merged
    assert service.name_reuse(loader.db, B) == []                       # and nothing of it shows in the other tenant
    # two resources that hold the same name at the same time are not a reuse
    loader.pipeline.ingest(ctx, [dict(pod("uid-twin", T("11:21")), identity={"provider": "kubernetes", "scope": "cluster-reuse"})])
    assert len(service.name_reuse(loader.db, A)) == 1
