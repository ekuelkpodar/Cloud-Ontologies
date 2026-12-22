"""Adapter contracts for the optional sibling systems. No sibling service is contacted by any test here."""
import math

import pytest

from aci.governance.policy import AegisAdapter
from aci.graph.view import GraphView
from aci.integrations import defense, matrix, unde
from conftest import T

A = "demo-freight"


@pytest.fixture(scope="module")
def view(demo):
    return GraphView(demo.db, A, T("10:40"))


def test_export_keeps_direction_explicit_and_hides_identifiers(view, ids):
    ex = unde.export_snapshot(view)
    assert ex["direction"] == "consumer_to_provider" and ex["impact_direction"] == "provider_to_consumer"
    assert (ex["impact_src"], ex["impact_dst"]) == (ex["dst"], ex["src"])
    booking, orders = ex["index_to_id"].index(ids.booking), ex["index_to_id"].index(ids.orders)
    assert (booking, orders) in set(zip(ex["src"], ex["dst"], strict=True))
    assert (orders, booking) in set(zip(ex["impact_src"], ex["impact_dst"], strict=True))
    assert len(ex["edge_assertions"]) == len(ex["src"]) and all(ex["edge_assertions"])
    numeric = {k: v for k, v in ex.items() if k != "index_to_id"}
    assert "r_" not in str({k: numeric[k] for k in ("src", "dst", "impact_src", "impact_dst")})
    assert unde.export_snapshot(view)["digest"] == ex["digest"]


def test_lossy_flattening_of_fallback_groups_is_refused(view):
    ex = unde.export_snapshot(view)
    if ex["alternative_groups"]:
        with pytest.raises(unde.Unsupported, match="lossy"):
            unde.static_graph_arguments(ex)
    plain = {**ex, "alternative_groups": []}
    args = unde.static_graph_arguments(plain, impact=True)
    assert args["directed"] is True and args["src"] == ex["impact_src"]
    forced = {**ex, "alternative_groups": [{"consumer": 0, "primary": 1, "fallback": 2}]}
    with pytest.raises(unde.Unsupported):
        unde.static_graph_arguments(forced)


def test_reverse_reachability_is_exploratory_and_reaches_the_consumer(view, ids):
    ex = unde.export_snapshot(view)
    out = unde.reverse_reachability(ex, ex["index_to_id"].index(ids.orders))
    assert ids.booking in out["consumers"] and out["not_an_intervention_prediction"] is True


def test_unavailable_models_return_unsupported():
    assert unde.validate_capabilities("jackson-network")["status"] == "unsupported"
    assert unde.validate_capabilities("mm1-sojourn")["status"] == "supported"
    assert unde.run_experiment("jackson-network", {})["status"] == "unsupported"
    assert unde.run_experiment("mm1-sojourn", {"arrival_rps": 30, "service_rps": 25})["status"] == "unsupported"   # unstable
    assert unde.run_experiment("mm1-sojourn", {"arrival_rps": 30})["status"] == "invalid"


def test_reference_results_are_labelled_and_match_closed_forms():
    r = unde.run_experiment("mm1-sojourn", {"arrival_rps": 20, "service_rps": 25}, seed=3)
    caps = unde.validate_capabilities()
    if caps["installed"]:
        assert r["engine"] == "unde" and r["relative_difference"] < 1e-6
    else:
        assert r["engine"] == "local-reference" and "NOT an UNDE result" in r["label"]
    assert math.isclose(r["result"]["mean_sojourn_s"], 0.2, rel_tol=1e-6)
    b = unde.run_experiment("erlang-b", {"offered_erlangs": 2.0, "servers": 2})
    assert math.isclose(b["result"]["blocking_probability"], 0.4, rel_tol=1e-9)          # (2²/2)/(1+2+2)
    assert unde.run_experiment("mm1-sojourn", {"arrival_rps": 20, "service_rps": 25}, seed=3)["provenance"] == r["provenance"]


def test_import_checks_adapter_version_and_never_writes(view, demo):
    before = demo.db.query("SELECT count(*) AS n FROM assertions")[0]["n"]
    r = unde.run_experiment("erlang-b", {"offered_erlangs": 2.0, "servers": 2})
    got = unde.import_results(r)
    assert got["evidence_kind"] == "simulated" and got["writes_observed_state"] is False
    with pytest.raises(unde.Unsupported, match="version mismatch"):
        unde.import_results({**r, "adapter": "unde-adapter-9.9"})
    with pytest.raises(unde.Unsupported):
        unde.import_results(unde.run_experiment("jackson-network", {}))
    with pytest.raises(unde.Unsupported):
        unde.import_results({**r, "result": {"blocking_probability": float("nan")}})
    ex = unde.export_snapshot(view)
    assert unde.import_results({**r, "node": {"0": 1.0}}, ex)["node"] == {ex["index_to_id"][0]: 1.0}
    assert demo.db.query("SELECT count(*) AS n FROM assertions")[0]["n"] == before


def test_defense_envelope_matches_inspected_contract_and_leaks_nothing(view, demo):
    page = defense.export_resources(view, generated_at=T("10:40"), tenant_ref="tenant-ref-1")
    env = page["envelope"]
    assert defense.check(env) == [] and env["data_label"] == "synthetic" and page["total"] == len(env["records"]) > 20
    assert {r["provider"] for r in env["records"]} == {"aws", "azure", "gcp", "other"}
    text = str(env)
    assert A not in text and "booking" not in text and "arn:" not in text
    other = {r["resource_id"] for r in demo.db.query("SELECT resource_id FROM resources WHERE tenant_id != ?", (A,))}
    assert not other & {r["resource_ref"] for r in env["records"]}
    assert defense.check({**env, "extra": 1}) and defense.check({**env, "contract_version": "0.2"})
    bad = {**env, "records": [{**env["records"][0], "display_name": "x"}]}
    assert defense.check(bad)


def test_aegis_adapter_never_dispatches():
    adapter = AegisAdapter()
    doc = {"proposer": "agent", "tenant": A, "operation": "set_replicas", "target": {"uid": "u"}, "from": 4, "to": 5,
           "plan_digest": "sha256:x", "expected_version": 1, "requested_mode": "simulated", "expires_at": T("10:42")}
    assert adapter.build_request(doc)["context"]["plan_digest"] == "sha256:x"
    for answer in ({"decision": "ALLOW"}, {"decision": "AWAIT_APPROVAL"}, {"decision": "DENY"}, {"decision": "MAYBE"}, {}, None):
        assert adapter.interpret(answer)["dispatch"] is False
    assert adapter.interpret({"decision": "ALLOW"})["status"] == "pending_independent_verification"
    assert adapter.interpret(None)["status"] == "denied"


def test_capability_matrix_uses_only_honest_labels_and_no_live_contact():
    rows = matrix.matrix()
    allowed = {"tested locally", "fixture-tested", "implemented but unverified", "blocked", "planned"}
    assert {r["status"] for r in rows} <= allowed and not any(r["live_contact"] for r in rows)
    by = {r["integration"]: r for r in rows}
    assert by["AEGIS-T2A"]["status"] == "implemented but unverified"
    assert by["Kubernetes lab (kind)"]["status"] == "implemented but unverified"
    assert "| Integration |" in matrix.as_markdown()


def test_deploy_manifests_parse_and_stay_closed(repo_root):
    """Static checks only: the manifests are labelled unverified and were never applied or run."""
    import yaml
    compose = yaml.safe_load((repo_root / "deploy/compose.yaml").read_text())
    assert compose["networks"]["internal"]["internal"] is True
    default = [p for svc in compose["services"].values() if not svc.get("profiles") for p in svc.get("ports", [])]
    assert default == ["127.0.0.1:8000:8000"]                       # without an opt-in profile only the API is published
    published = {name: svc["ports"] for name, svc in compose["services"].items() if svc.get("ports")}
    assert published == {"api": ["127.0.0.1:8000:8000"], "neo4j": ["127.0.0.1:7474:7474"]}   # every published port is loopback
    assert compose["services"]["neo4j"]["profiles"] == ["neo4j"]
    assert "ports" not in compose["services"]["opa"] and "ports" not in compose["services"]["postgres"]
    docs = [d for f in sorted((repo_root / "deploy/lab").glob("*.yaml")) for d in yaml.safe_load_all(f.read_text()) if d]
    kinds = {d["kind"] for d in docs}
    assert {"Namespace", "NetworkPolicy", "Role", "RoleBinding", "Deployment", "Cluster"} <= kinds
    assert not kinds & {"ClusterRole", "ClusterRoleBinding", "Secret"}
    role = next(d for d in docs if d["kind"] == "Role")
    assert all(r["resourceNames"] == ["booking-api"] for r in role["rules"])
    assert all("delete" not in r["verbs"] and "*" not in r["verbs"] for r in role["rules"])
    for f in (repo_root / "deploy/lab").glob("*.yaml"):
        assert "UNVERIFIED" in f.read_text().upper()                 # never applied to any cluster
    for f in (repo_root / "deploy/compose.yaml", repo_root / "deploy/Dockerfile"):
        text = f.read_text()
        assert "VERIFIED LOCALLY" in text and "NOT verified" in text   # run by hand once; the header says what was not covered
