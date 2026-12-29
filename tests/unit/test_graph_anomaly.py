"""The structural anomaly rules on small graphs whose right answer is known, and the scored evaluation's shape."""
import numpy as np
import pytest

from aci.graph import anomaly, anomaly_eval, sparse
from aci.graph.anomaly import Context


def estate():
    """Three services in a chain on a database, two workloads with three pods each, two teams, two roles."""
    names = ["web", "api", "ledger", "db", "db2", "w-api", "w-ledger", "p1", "p2", "p3", "p4", "p5", "p6", "team-a", "team-b", "role-a", "role-b", "node"]
    classes = ["Service", "Service", "Service", "Database", "Database", "Workload", "Workload", *["Pod"] * 6, "Team", "Team", "Role", "Role", "Node"]
    at = {n: i for i, n in enumerate(names)}
    rows = [("web", "api", "dependsOn"), ("web", "api", "routesTo"), ("api", "ledger", "dependsOn"), ("api", "ledger", "routesTo"), ("ledger", "db", "dependsOn"),
            ("api", "w-api", "realizedBy"), ("ledger", "w-ledger", "realizedBy"), ("p1", "w-api", "partOf"), ("p2", "w-api", "partOf"), ("p3", "w-api", "partOf"),
            ("p4", "w-ledger", "partOf"), ("p5", "w-ledger", "partOf"), ("p6", "w-ledger", "partOf"), *[(f"p{i}", "node", "hostedOn") for i in range(1, 7)],
            ("web", "team-a", "ownedBy"), ("api", "team-a", "ownedBy"), ("ledger", "team-b", "ownedBy"), ("w-api", "role-a", "assumes"), ("w-ledger", "role-b", "assumes"),
            ("role-b", "db", "canAccess")]
    return sparse.from_edges(len(names), [(at[a], at[b], p) for a, b, p in rows], classes=classes, ids=names, tenant_id="t"), at


def step(base, at, add=(), remove=(), add_nodes=()):
    return sparse.edit(base, add_edges=[(at.get(a, a), at.get(b, b), p) for a, b, p in add], remove_edges=[(at[a], at[b], p) for a, b, p in remove], add_nodes=add_nodes)


def found(result):
    return sorted((f["detector"], f["subject"]) for f in result["findings"])


def test_no_change_and_ordinary_scaling_produce_no_finding():
    base, at = estate()
    assert anomaly.compare(base, base)["findings"] == []
    grown = step(base, at, add=[(18, "w-api", "partOf"), (18, "node", "hostedOn"), (19, "w-ledger", "partOf")], remove=[("p3", "w-api", "partOf"), ("p3", "node", "hostedOn")],
                 add_nodes=["Pod", "Pod"])
    out = anomaly.compare(base, grown)
    assert out["findings"] == [] and out["considered"]["relationships_added"] == 3 and out["considered"]["after_elastic_and_expected"] == 0
    two_left = step(base, at, remove=[("p3", "w-api", "partOf")])
    assert anomaly.compare(base, two_left)["findings"] == []                                     # three to two is a scale-down


def test_each_rule_fires_on_its_change_and_says_what_it_is_not():
    base, at = estate()
    cases = {
        "new_dependency": step(base, at, add=[("web", "ledger", "dependsOn"), ("web", "ledger", "routesTo")]),
        "vanished_dependency": step(base, at, remove=[("web", "api", "dependsOn"), ("web", "api", "routesTo")]),
        "dependency_cycle": step(base, at, add=[("ledger", "web", "dependsOn"), ("ledger", "web", "routesTo")]),
        "redundancy_loss": step(base, at, remove=[("p2", "w-api", "partOf"), ("p3", "w-api", "partOf")]),
        "privilege_relationship": step(base, at, add=[("role-a", "db", "canAccess")]),
        "ownership_change": step(base, at, add=[("api", "team-b", "ownedBy")], remove=[("api", "team-a", "ownedBy")]),
        "layer_mismatch": step(base, at, add=[("web", "ledger", "routesTo")]),
        "unexpected_relationship_type": step(base, at, add=[("w-api", "db", "canAccess")]),
        "fragmentation": step(base, at, remove=[("api", "ledger", "dependsOn"), ("api", "ledger", "routesTo")]),
    }
    for detector, after in cases.items():
        out = anomaly.compare(base, after, spectral_checks=False)
        mine = [f for f in out["findings"] if f["detector"] == detector]
        assert len(mine) == 1, (detector, found(out))
        f = mine[0]
        assert f["is_root_cause"] is False and f["authorizes_change"] is False and f["benign_alternatives"] and f["recommended_investigation"]
        assert f["tenant"] == "t" and f["graph_before"] == base.key and f["graph_after"] == after.key and f["evidence"] and 0 < f["confidence"] < 1
        assert ("fixed rule" in f["uncertainty"] or "fixed floor" in f["uncertainty"]) and f["severity"] in ("low", "medium", "high")
        assert "not necessarily a change in the system" in f["uncertainty"]
    loop = [f for f in anomaly.compare(base, cases["dependency_cycle"], spectral_checks=False)["findings"] if f["detector"] == "dependency_cycle"][0]
    assert loop["severity"] == "high" and loop["current_value"] == 3 and loop["evidence"] == [{"from": "ledger", "predicate": "dependsOn", "to": "web"}]
    lost = [f for f in anomaly.compare(base, cases["redundancy_loss"], spectral_checks=False)["findings"] if f["detector"] == "redundancy_loss"][0]
    assert (lost["baseline_value"], lost["current_value"], lost["magnitude"]) == (3, 1, -2)
    unexpected = [f for f in anomaly.compare(base, cases["unexpected_relationship_type"], spectral_checks=False)["findings"] if f["detector"] == "unexpected_relationship_type"][0]
    assert unexpected["severity"] == "high" and "(Workload canAccess Database)" in unexpected["what"]


def test_concentration_needs_a_real_jump():
    base, at = estate()
    callers = [(18 + i, "db2", "dependsOn") for i in range(6)]
    many = step(base, at, add=callers, add_nodes=["Service"] * 6)
    out = anomaly.compare(base, many, spectral_checks=False)
    assert [f["subject"] for f in out["findings"] if f["detector"] == "dependency_concentration"] == ["db2"]
    few = step(base, at, add=callers[:3], add_nodes=["Service"] * 3)
    assert not [f for f in anomaly.compare(base, few, spectral_checks=False)["findings"] if f["detector"] == "dependency_concentration"]


def test_a_declared_change_is_expected_and_a_declared_partial_scan_is_a_gap_not_a_deletion():
    base, at = estate()
    change = step(base, at, add=[("web", "ledger", "dependsOn"), ("web", "ledger", "routesTo"), ("role-a", "db", "canAccess")])
    assert {d for d, _ in found(anomaly.compare(base, change, spectral_checks=False))} == {"new_dependency", "privilege_relationship"}
    declared = anomaly.compare(base, change, context=Context(expected_nodes=frozenset({"web", "role-a"})), spectral_checks=False)
    assert declared["findings"] == [] and declared["considered"]["expected_nodes"] == 2
    unseen = step(base, at, remove=[("ledger", "db", "dependsOn"), ("role-b", "db", "canAccess")])
    plain = anomaly.compare(base, unseen, spectral_checks=False)
    assert ("vanished_dependency", "ledger|dependsOn|db") in found(plain)                        # with nothing said, it reads as a deletion
    partial = anomaly.compare(base, unseen, context=Context(incomplete_classes=frozenset({"Database"})), spectral_checks=False)
    assert [f["detector"] for f in partial["findings"]] == ["coverage_gap"] and partial["considered"]["left_out_as_coverage_gap"] == 2
    assert "not treated as deleted" in partial["findings"][0]["what"] and partial["findings"][0]["severity"] == "low"


def test_a_class_that_mostly_disappears_is_a_suspected_gap_reported_once():
    history = anomaly_eval.baseline(3, n=600, steps=5)
    current = history[-1]
    case = anomaly_eval.make_case("partial_scan_undeclared", current, np.random.default_rng(1))
    out = anomaly.compare(current, case["after"], history=history, context=case["context"], spectral_checks=False)
    gaps = [f for f in out["findings"] if f["detector"] == "coverage_gap"]
    assert len(gaps) == 1 and "Suspected, not declared." in gaps[0]["what"] and "cannot be told apart" in gaps[0]["coverage"] and gaps[0]["severity"] == "medium"
    assert not [f for f in out["findings"] if f["detector"] in ("vanished_dependency", "fragmentation", "redundancy_loss")]
    assert out["baseline_sufficient"] and out["baseline_steps"] == 5


def test_findings_are_stable_grouped_and_never_cross_tenants():
    base, at = estate()
    after = step(base, at, add=[("web", "ledger", "dependsOn"), ("role-a", "db", "canAccess"), ("web", "db", "dependsOn")])
    first, second = anomaly.compare(base, after, spectral_checks=False), anomaly.compare(base, after, spectral_checks=False)
    assert [f["finding_id"] for f in first["findings"]] == [f["finding_id"] for f in second["findings"]]
    assert [f["severity"] for f in first["findings"]] == sorted((f["severity"] for f in first["findings"]), key=["high", "medium", "low"].index)
    web = [g for g in first["groups"] if len(g["findings"]) > 1]
    assert web and all(len(g["findings"]) >= 1 for g in first["groups"]) and sum(len(g["findings"]) for g in first["groups"]) == len(first["findings"])
    other = sparse.from_edges(base.n, [], tenant_id="someone-else")
    with pytest.raises(ValueError, match="different tenants"):
        anomaly.compare(base, other)
    with pytest.raises(ValueError, match="different tenants"):
        anomaly.compare(base, after, history=[other])


def test_the_scored_evaluation_reports_what_it_gets_wrong():
    report = anomaly_eval.evaluate(seeds=(0,), n=600, repeats=1, spectral_checks=False)
    assert report["generated_not_observed"] and report["steps_scored"] == len(anomaly_eval.CASES)
    cases = report["cases"]
    for quiet in ("normal_scaling", "scale_down_to_two", "declared_change"):
        assert cases[quiet] == {"cases": 1, "detected": 0, "false_positives": 0}, quiet       # a scaling event is not an incident
    for kind in anomaly_eval.CASES[:10] + ("partial_scan_declared", "partial_scan_undeclared"):
        assert cases[kind]["detected"] == 1, kind
    assert cases["ordinary_rewiring"]["false_positives"] >= 1                                    # a known cost: every access change is reported
    assert cases["small_partial_scan_undeclared"]["false_positives"] >= 1                        # a known failure: too small to suspect
    assert report["detectors"]["privilege_relationship"]["precision"] < 1 and "symmetry_break (no labelled case)" in report["not_evaluated"]
    assert set(anomaly_eval.DEVELOPMENT_SEEDS).isdisjoint(anomaly_eval.HELD_OUT_SEEDS)
