"""M3 exit test over HTTP: select booking, inspect a claim, change time, see the corrected owner, export evidence.
Plus API contracts: auth, problem details, pagination bounds, validation, and cross-tenant isolation (CQ18)."""

import json

import pytest

from tests.conftest import A, B, Ids, T, auth


def get(api, path, token="demo-freight-analyst", **params):
    return api.get(path, params=params, headers=auth(token))


def test_walkthrough_select_booking_inspect_claim_change_time_export(api, ids):
    found = get(api, "/v1/resources", type="Microservice", q="Booking").json()
    booking = next(i for i in found["items"] if i["id"] == ids.booking)
    assert booking["owner"]["label"] == "team-booking-core"
    detail = get(api, f"/v1/resources/{booking['id']}").json()
    assert detail["provenance"]["native_id"].startswith("withheld")
    deps = {(d["provider_label"], d["strength"], d["condition"]) for d in detail["dependencies"]}
    assert deps == {("orders-db", "hard", "accept-booking"), ("rate-cache-0001", "soft", "accept-booking"), ("confirmations", "hard", "confirm-booking")}
    # change time: what did we believe at 10:20 about 10:15?
    then = get(api, f"/v1/resources/{booking['id']}", valid_at=T("10:15"), known_at=T("10:20")).json()
    assert then["owner"]["label"] == "team-dispatch-platform"
    old_claim = then["owner"]["assertions"][0]["assertion_id"]
    claim = get(api, f"/v1/assertions/{old_claim}").json()
    assert claim["versions"][0]["recorded_to"] == "2026-01-01T10:30:00.000000Z" and "correction" in claim["explanation"][0]
    assert [r["object_label"] for r in claim["claim_lineage"]] == ["team-dispatch-platform", "team-dispatch-platform", "team-booking-core"]
    assert claim["evidence"]["event_id"] == "catalog-owner-0900" and claim["evidence"]["envelope"]["attributes"]["evidence_ref"] == "catalog-export-2"
    bundle = get(api, f"/v1/assertions/{old_claim}/evidence").json()
    assert bundle["data_label"] == "synthetic" and bundle["bundle_digest"].startswith("sha256:") and len(bundle["manifest"]) == 1
    assert "demo-freight" not in json.dumps(bundle["tenant_ref"])


def test_neighborhood_is_bounded_and_labels_evidence_kinds(api, ids):
    hood = get(api, "/v1/graph/neighborhood", center=ids.booking, depth=1, valid_at=T("10:10")).json()
    kinds = {(e["predicate"], e["evidence_kind"]) for e in hood["edges"] if e["subject"] == ids.booking}
    assert ("dependsOn", "declared") in kinds and ("calls", "observed") in kinds and ("candidateDependsOn", "inferred") in kinds
    assert len(hood["nodes"]) < 30
    assert get(api, "/v1/graph/neighborhood", center=ids.booking, depth=9).status_code == 422
    assert get(api, "/v1/resources", limit=5000).status_code == 422


def test_neighborhood_follows_one_direction_or_one_relationship_and_says_when_it_was_cut_short(api, ids):
    def hood(**params):
        return get(api, "/v1/graph/neighborhood", center=ids.orders, valid_at=T("10:10"), **params).json()

    both, out, into = hood(depth=1), hood(depth=1, direction="out"), hood(depth=1, direction="in")
    ids_of = lambda h: {n["id"] for n in h["nodes"]}  # noqa: E731
    assert both["truncated"] is False and both["direction"] == "both"
    assert ids.booking in ids_of(into) and ids.booking not in ids_of(out)          # the booking service depends on the database, not the reverse
    assert ids_of(out) | ids_of(into) == ids_of(both) and ids_of(out) != ids_of(into)
    only = hood(depth=2, direction="in", predicate="dependsOn")
    assert only["predicates"] == ["dependsOn"] and ids.booking in ids_of(only)
    for node in ids_of(only) - {ids.orders}:                                        # every other entity got there through a dependsOn edge
        assert any(e["predicate"] == "dependsOn" and e["subject"] == node for e in only["edges"])
    cut = hood(depth=3, limit=3)
    assert cut["truncated"] is True and len(cut["nodes"]) == 3
    assert get(api, "/v1/graph/neighborhood", center=ids.orders, direction="sideways").status_code == 422


def test_resource_detail_says_how_fresh_each_source_is_at_the_knowledge_time(api, ids):
    now = get(api, f"/v1/resources/{ids.booking_deploy}").json()["freshness"]
    assert now["sources"] and all(s["age_seconds"] >= 0 and s["last_reported_at"] <= now["as_of"] for s in now["sources"])
    assert all(s["stale"] == (s["age_seconds"] > now["stale_after_seconds"]) for s in now["sources"])
    earlier = get(api, f"/v1/resources/{ids.booking_deploy}", valid_at=T("09:00"), known_at=T("09:00")).json()["freshness"]
    assert all(s["last_reported_at"] <= earlier["as_of"] for s in earlier["sources"])        # nothing learned later leaks in
    later = get(api, f"/v1/resources/{ids.booking_deploy}", known_at="2026-01-02T10:40:00Z", valid_at="2026-01-02T10:40:00Z").json()["freshness"]
    assert later["sources"] and all(s["stale"] for s in later["sources"])                    # a day on, every report is old


def test_diff_and_snapshots(api):
    a = api.post("/v1/snapshots", json={"name": "before", "as_of": T("10:15"), "known_at": T("10:20")}, headers=auth()).json()
    b = api.post("/v1/snapshots", json={"name": "after"}, headers=auth()).json()
    again = api.post("/v1/snapshots", json={"name": "before", "as_of": T("10:15"), "known_at": T("10:20")}, headers=auth()).json()
    assert again["snapshot_id"] == a["snapshot_id"] and a["digest"] != b["digest"]  # creating the same snapshot twice is idempotent
    d = get(api, "/v1/snapshots/diff", from_snapshot=a["snapshot_id"], to_snapshot=b["snapshot_id"]).json()
    assert d["summary"] == {"telemetry": 4, "deployment": 1, "late-correction": 2}
    assert get(api, "/v1/snapshots/diff", from_snapshot=a["snapshot_id"]).status_code == 400


def test_impact_what_if_writes_nothing(api, ids):
    before = get(api, "/v1/quality").json()["counts"]
    out = get(api, "/v1/graph/impact", unavailable=[ids.cache]).json()
    assert {c["label"]: c["state"] for c in out["capabilities"]} == {"Accept freight bookings": "Degraded", "Confirm freight bookings": "Operational"}
    assert get(api, "/v1/quality").json()["counts"] == before


def test_ontology_search_and_validation(api):
    terms = get(api, "/v1/ontology/terms", q="dependsOn").json()
    assert any(t["name"] == "dependsOn" and t["registry"] for t in terms["items"])
    vm = next(t for t in get(api, "/v1/ontology/terms", q="VirtualMachine", kind="class").json()["items"] if t["name"] == "VirtualMachine")
    assert {m["provider"] for m in vm["provider_mappings"]} == {"aws", "azure", "gcp", "oci"}
    assert any(t["deprecated"] and t["successor"] for t in get(api, "/v1/ontology/terms", q="requires").json()["items"])
    bad = """@prefix u: <https://example.org/ucio/core/> . @prefix ex: <https://example.org/x/> .
        ex:a a u:DependencyAssertion ; u:consumer ex:s ; u:provider ex:s ."""
    report = api.post("/v1/validation", json={"content": bad}, headers=auth()).json()
    assert report["conforms"] is False and report["persisted"] is False and report["violations"]
    remote = {"format": "json-ld", "content": json.dumps({"@context": "https://attacker.invalid/ctx.jsonld", "@id": "x"})}
    assert api.post("/v1/validation", json=remote, headers=auth()).status_code == 400
    assert api.post("/v1/validation", json={"content": "x", "path": "/etc/passwd"}, headers=auth()).status_code == 422


def test_quality_reports_partial_coverage_conflicts_and_staleness(api):
    q = get(api, "/v1/quality").json()
    assert q["source_summary"]["access_denied"] == 1 and q["unmapped_kinds"][0]["native_kind"] == "AWS::DynamoDB::Table"
    assert q["conflicts"][0]["subject_label"] == "Booking API" and q["quarantine"][0]["reason"] == "charge_invalid"
    assert any(f["stale"] and f["name"] == "cache.hit_ratio" for f in q["metric_freshness"])
    assert q["projection"]["consistent"] and q["projection"]["pending"] == 0 and q["live_connectors"]["status"] == "none"


def test_quality_warns_about_inventory_sources_that_have_not_completed_a_scan_recently(api, demo):
    from aci.api import service
    q = get(api, "/v1/quality").json()
    never = [s for s in q["sources"] if s["last_complete_at"] is None]
    assert never and all(s["stale"] and s["age_seconds"] is None for s in never)          # the access-denied scan never completed
    fresh = [s for s in q["sources"] if s["last_complete_at"]]
    assert fresh and all(not s["stale"] and 0 <= s["age_seconds"] <= q["source_stale_after_seconds"] for s in fresh)
    assert q["stale_sources"] == sorted({f"{s['source']} / {s['native_kind']}" for s in never})
    later = service.quality(demo.db, A, "2026-01-02T10:40:00Z", demo.clock)               # the same store read a day later
    assert all(s["stale"] for s in later["sources"]) and len(later["stale_sources"]) > len(q["stale_sources"])


def test_auth_and_problem_details(api, ids):
    r = api.get("/v1/resources")
    assert r.status_code == 401 and r.headers["content-type"].startswith("application/problem+json") and r.json()["request_id"]
    assert api.get("/v1/resources", headers={"Authorization": "Bearer nope"}).status_code == 401
    r = api.post("/v1/ingestions", json={"pack": "inventory"}, headers=auth("demo-freight-analyst"))
    assert r.status_code == 403
    r = api.get("/v1/resources/r_doesnotexist", headers={**auth(), "X-Request-ID": "req-123"})
    assert r.status_code == 404 and r.json()["request_id"] == "req-123" and r.headers["X-Request-ID"] == "req-123"
    assert get(api, "/v1/resources", valid_at="yesterday").status_code == 400
    assert api.get("/v1/health").json()["live_connectors"] == "none"


def test_ingestion_replay_over_api_is_a_noop(api):
    counts = get(api, "/v1/quality").json()["counts"]
    r = api.post("/v1/ingestions", json={"pack": "all"}, headers={**auth("demo-freight-operator"), "Idempotency-Key": "k1"})
    assert r.status_code == 201 and sum(s["report"]["accepted"] for s in r.json()["steps"] if s["report"]) == 0
    assert api.post("/v1/ingestions", json={"pack": "all"}, headers={**auth("demo-freight-operator"), "Idempotency-Key": "k1"}).json()["idempotent_replay"]
    assert get(api, "/v1/quality").json()["counts"] == counts
    assert api.post("/v1/ingestions", json={"pack": "../../etc"}, headers=auth("demo-freight-operator")).status_code == 422


# ---------------------------------------------------------------- CQ18: a second tenant learns nothing about the first
@pytest.fixture(scope="module")
def secrets_of_a(api, ids):
    listing = get(api, "/v1/resources", limit=200).json()["items"]
    hood = get(api, "/v1/graph/neighborhood", center=ids.booking, depth=2).json()
    return {"resource_ids": {i["id"] for i in listing}, "assertion_ids": {e["assertion_id"] for e in hood["edges"]}}


def test_cq18_second_tenant_cannot_see_or_infer_first_tenant_resources(api, ids, secrets_of_a):
    rival = "demo-rival-analyst"
    a_ids, a_claims = secrets_of_a["resource_ids"], secrets_of_a["assertion_ids"]
    # search and counts
    listing = get(api, "/v1/resources", rival, limit=200).json()
    assert not {i["id"] for i in listing["items"]} & a_ids
    assert listing["total"] == get(api, "/v1/resources", rival, limit=1).json()["total"]
    # direct access, traversal, exports: identical 'not found' whether the id exists in another tenant or nowhere
    probes = [f"/v1/resources/{ids.booking}", f"/v1/assertions/{next(iter(a_claims))}", f"/v1/assertions/{next(iter(a_claims))}/evidence"]
    for path in probes:
        theirs, nowhere = get(api, path, rival), get(api, path.replace(ids.booking, "r_" + "a" * 32).replace(next(iter(a_claims)), "a_" + "a" * 24), rival)
        assert theirs.status_code == nowhere.status_code == 404
        assert {k: v for k, v in theirs.json().items() if k not in ("request_id", "instance")} == {k: v for k, v in nowhere.json().items() if k not in ("request_id", "instance")}
    assert get(api, "/v1/graph/neighborhood", rival, center=ids.booking).status_code == 404
    assert get(api, "/v1/graph/impact", rival, unavailable=[ids.orders]).status_code == 404
    # quality, questions, snapshots and time marks expose only the caller's tenant
    blob = json.dumps([get(api, p, rival).json() for p in ("/v1/quality", "/v1/snapshots", "/v1/time")]
                      + [get(api, f"/v1/questions/{n}", rival).json() for n in range(1, 14)])
    assert not [x for x in a_ids | a_claims if x in blob]
    assert "team-booking-core" not in blob and "0.9200" not in blob  # tenant A's owner correction and charges
    assert get(api, "/v1/questions/2", rival).json()["answer"]["owner_status"] == "unknown"
    assert get(api, "/v1/snapshots", rival).json()["items"] == [] or all(s["name"] != "before" for s in get(api, "/v1/snapshots", rival).json()["items"])
    # the rival's own same-named service resolves to a different id
    theirs = Ids(B, "222222222222/us-east-1")
    assert get(api, f"/v1/resources/{theirs.booking}", rival).json()["resource"]["label"] == "Booking API"
    # a tenant named in the request is ignored: there is no tenant parameter
    assert get(api, "/v1/resources", rival, tenant="demo-freight", limit=200).json()["total"] == listing["total"]


def test_alias_lookup_route_takes_the_alias_in_the_body_and_needs_a_token(api):
    body = {"alias_kind": "hostname", "alias": "nothing-recorded"}
    assert api.post("/v1/aliases/lookup", json=body).status_code == 401
    out = api.post("/v1/aliases/lookup", json=body, headers=auth())
    assert out.status_code == 200 and out.json()["candidates"] == [] and out.json()["ambiguous"] is False
    assert api.post("/v1/aliases/lookup", json={**body, "alias": ""}, headers=auth()).status_code == 422
    assert api.post("/v1/aliases/lookup", json={**body, "tenant_id": "demo-rival"}, headers=auth()).status_code == 422


def test_request_quota_is_per_tenant_says_when_to_retry_and_forgets_old_minutes(monkeypatch):
    from fastapi.testclient import TestClient

    import aci.api.app as api
    from aci.api.app import create_app
    clock = {"t": 120.0}
    monkeypatch.setattr(api, "RATE_LIMIT_PER_MINUTE", 3)
    monkeypatch.setattr(api.time, "monotonic", lambda: clock["t"])
    client = TestClient(create_app(load_demo=False))
    a, b = {"Authorization": "Bearer demo-freight-analyst"}, {"Authorization": "Bearer demo-rival-analyst"}
    assert [client.get("/v1/me", headers=a).status_code for _ in range(4)] == [200, 200, 200, 429]
    refused = client.get("/v1/me", headers=a)
    assert refused.status_code == 429 and refused.headers["content-type"].startswith("application/problem+json")
    assert refused.headers["Retry-After"] == "60" and refused.json()["retry_after_seconds"] == 60
    assert client.get("/v1/me", headers=b).status_code == 200            # another tenant is not affected
    assert client.get("/v1/me").status_code == 401                        # an anonymous request is refused before it is counted
    clock["t"] = 185.0                                                    # the next minute
    assert client.get("/v1/me", headers=a).status_code == 200
    assert {minute for _, minute in client.app.state.aci.rate} == {3}   # earlier minutes were dropped


def test_answers_carry_the_snapshot_id_resources_filter_by_scope_and_a_reused_key_is_refused():
    from fastapi.testclient import TestClient

    from aci.api.app import create_app
    client = TestClient(create_app(load_demo=True))
    a = auth("demo-freight-analyst")
    answer = client.get("/v1/questions/1", headers=a).json()
    recorded = client.post("/v1/snapshots", headers=auth("demo-freight-operator"), json={"name": "same times"}).json()
    assert answer["snapshot_id"] == recorded["snapshot_id"] and answer["snapshot_id"].startswith("s_")
    earlier = client.get("/v1/questions/1", headers=a, params={"valid_at": T("09:30")}).json()
    assert earlier["snapshot_id"] != answer["snapshot_id"]                 # another time, another graph state
    assert client.get("/v1/questions/1", headers=auth("demo-rival-analyst")).json()["snapshot_id"] != answer["snapshot_id"]
    for n in range(1, 14):
        assert "snapshot_id" in client.get(f"/v1/questions/{n}", headers=a).json(), n

    everything = client.get("/v1/resources", headers=a, params={"limit": 200}).json()
    scoped = [i for i in everything["items"] if i["scopes"]]
    scope = scoped[0]["scopes"][0]["id"]
    page = client.get("/v1/resources", headers=a, params={"scope": scope, "limit": 200}).json()
    assert 0 < page["total"] < everything["total"]
    assert {i["id"] for i in page["items"]} == {i["id"] for i in scoped if scope in {s["id"] for s in i["scopes"]}}
    assert client.get("/v1/resources", headers=auth("demo-rival-analyst"), params={"scope": scope}).json()["total"] == 0   # a foreign scope id matches nothing

    op = auth("demo-freight-operator") | {"Idempotency-Key": "ingest-once"}
    first = client.post("/v1/ingestions", headers=op, json={"pack": "inventory"})
    assert first.status_code == 201 and client.post("/v1/ingestions", headers=op, json={"pack": "inventory"}).json()["idempotent_replay"] is True
    clash = client.post("/v1/ingestions", headers=op, json={"pack": "catalog"})
    assert clash.status_code == 409 and clash.json()["title"] == "Idempotency key reused"


def test_shortest_supporting_path_names_a_statement_for_every_hop(api, ids):
    everything = get(api, "/v1/resources", limit=200).json()["items"]
    by_label = {}
    for r in everything:
        by_label.setdefault(r["label"], r["id"])
    src, dst = by_label["Booking API"], by_label["orders-db"]
    out = get(api, "/v1/graph/path", source=src, target=dst).json()
    assert out["found"] is True and 1 <= out["length"] == len(out["hops"]) <= 3
    assert out["hops"][0]["from"] == src and out["hops"][-1]["to"] == dst
    for before, after in zip(out["hops"], out["hops"][1:], strict=False):
        assert before["to"] == after["from"]                                    # the chain is unbroken
    for hop in out["hops"]:
        st = hop["statement"]
        ends = (st["subject"], st["object"]) if hop["direction"] == "forward" else (st["object"], st["subject"])
        assert ends == (hop["from"], hop["to"])
        assert get(api, f"/v1/assertions/{st['assertion_id']}").status_code == 200   # each hop is a real, inspectable statement
    assert out["evidence"] == [h["statement"]["assertion_id"] for h in out["hops"]]
    assert get(api, "/v1/graph/path", source=src, target=dst).json() == out   # stable
    assert get(api, "/v1/graph/path", source=src, target=src).json()["length"] == 0
    # before the dependency was recorded the path does not exist or is different; never an error
    early = get(api, "/v1/graph/path", source=src, target=dst, valid_at=T("07:00"), known_at=T("07:00"))
    assert early.status_code in (200, 404)
    assert get(api, "/v1/graph/path", "demo-rival-analyst", source=src, target=dst).status_code == 404


def test_ontology_terms_carry_constraints_query_examples_and_changes(api):
    found = get(api, "/v1/ontology/terms", q="Assertion", kind="class", limit=50).json()["items"]
    assertion = next(t for t in found if t["name"] == "Assertion")
    tenant = next(c for c in assertion["constraints"] if c["path"] == "tenant")
    assert tenant["min_count"] == tenant["max_count"] == 1 and tenant["suggested_repair"]
    dep = next(t for t in found if t["name"] == "DependencyAssertion")
    assert "cq05-soft-dependency-fallback.rq" in {q["file"] for q in dep["query_examples"]}
    assert all(q["text"].lstrip().startswith("#") and "SELECT" in q["text"] for q in dep["query_examples"])
    prop = get(api, "/v1/ontology/terms", q="validFrom").json()["items"][0]
    assert prop["constraints"] == [] and prop["constrained_on"] == ["Assertion"]
    modules = get(api, "/v1/ontology/modules").json()
    assert modules["changes"][0]["version"] == modules["version"] == "0.1.0" and modules["changes"][0]["entries"]


def test_quality_states_model_validation_without_overclaiming(api):
    own = get(api, "/v1/quality").json()["model_validation"]
    assert own["twin"]["calibration_status"] == "uncalibrated-synthetic" and own["twin"]["validated_against_a_real_system"] is False
    fc = own["forecast"]
    assert fc["available"] and fc["origin"] == "synthetic" and fc["tree_model"]["trained"] is False
    for h in fc["horizons"]:
        assert h["test_points"] > 0 and h["selected_on_validation"]
        if h["test_wape"] is not None:
            assert h["beats_last_value"] == (h["test_wape"] < h["last_value_test_wape"])
            assert 0 <= h["interval_test_coverage"] <= 1
    # the rival tenant has no demand series: the report says so and carries none of the first tenant's scores
    rival = get(api, "/v1/quality", token="demo-rival-analyst").json()["model_validation"]
    assert rival["forecast"] == {"available": False, "reason": rival["forecast"]["reason"]} and "horizons" not in rival["forecast"]
