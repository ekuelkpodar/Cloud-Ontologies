"""Posture rule answers on a hand-built view."""
from dataclasses import dataclass, field

import pytest

from aci.security import posture


@dataclass
class Node:
    id: str
    cls: str
    attrs: dict = field(default_factory=dict)
    provider: str = "test"
    present: bool = True
    recorded: str = "2026-01-01T09:00:00.000000Z"

    @property
    def sources(self):
        return [{"source": "s", "assertion_id": f"a-{self.id}", "recorded_from": self.recorded}]

    @property
    def label(self):
        return self.id


@dataclass
class View:
    nodes: dict
    edges: list
    tenant_id: str = "t"
    valid_at: str = "2026-01-01T10:00:00.000000Z"
    known_at: str = "2026-01-01T10:00:00.000000Z"


def view(nodes, edges=()):
    return View({n.id: n for n in nodes}, [{"subject_id": a, "predicate": p, "object_id": b} for a, p, b in edges])


def answers(out, rule):
    return {r["resource_id"]: r["status"] for r in out["results"] if r["rule_id"] == rule}


def test_each_answer_and_its_reason():
    v = view([Node("open", "Bucket", {"public_access": "Container"}), Node("closed", "Bucket", {"public_access": "None"}), Node("silent", "Bucket"),
              Node("odd", "Bucket", {"public_access": "sometimes"}), Node("gone", "Bucket", {"public_access": "Blob"}, present=False), Node("vm", "VirtualMachine"),
              Node("db", "DatabaseInstance", {"multi_az": True}), Node("db2", "DatabaseInstance"), Node("backup", "Backup"), Node("test-ok", "RestoreTest", {"outcome": "passed"}),
              Node("test-bad", "RestoreTest", {"outcome": "failed"}), Node("team", "Team")],
             [("backup", "snapshotOf", "db"), ("test-ok", "restoreTestOf", "db"), ("test-bad", "restoreTestOf", "db"), ("test-bad", "restoreTestOf", "db2"), ("db", "ownedBy", "team")])
    out = posture.evaluate(v, importance={"open": 30})
    assert answers(out, "storage.public-access") == {"open": "fail", "closed": "pass", "silent": "unknown", "odd": "unknown"}       # a removed bucket is not judged
    assert answers(out, "database.multi-zone") == {"db": "pass", "db2": "unknown"}
    assert answers(out, "database.backup-recorded") == {"db": "pass", "db2": "unknown"}
    assert answers(out, "database.restore-tested") == {"db": "pass", "db2": "fail"}      # one passed test is enough; only a failed one is a failure
    assert answers(out, "ownership.owner-recorded") == {"db": "pass", "db2": "fail"}
    first = out["results"][0]
    assert first["resource_id"] == "open" and first["publicly_exposed"] is True and first["priority"] == pytest.approx(3.0 * 2.0 * 3.0)    # dependents are capped at 20
    assert "not one the rule recognizes" in next(r["reason"] for r in out["results"] if r["resource_id"] == "odd")
    assert out["summary"]["by_rule"]["storage.public-access"]["not_applicable"] == 7 and out["summary"]["totals"]["stale"] == 0


def test_stale_facts_parameters_and_exceptions():
    v = view([Node("old", "Bucket", {"public_access": "None"}, recorded="2025-12-01T00:00:00.000000Z"), Node("new", "Bucket", {"public_access": "Blob"}),
              Node("k", "Cluster", {"kubernetes_version": "v1.31.4"}), Node("k2", "Cluster")])
    out = posture.evaluate(v)
    assert answers(out, "storage.public-access") == {"old": "stale", "new": "fail"} and answers(out, "kubernetes.version-supported") == {"k": "unknown", "k2": "unknown"}
    told = posture.evaluate(v, rule_ids=["kubernetes.version-supported"], parameters={"supported_kubernetes_minors": ["1.31", "1.32"]})
    assert answers(told, "kubernetes.version-supported") == {"k": "pass", "k2": "unknown"}
    assert answers(posture.evaluate(v, parameters={"supported_kubernetes_minors": ["1.33"]}), "kubernetes.version-supported")["k"] == "fail"
    excepted = posture.evaluate(v, exceptions=[{"rule_id": "storage.public-access", "resource_id": "new", "exception_id": "e", "owner": "o", "justification": "j",
                                                "expires_at": "2026-02-01T00:00:00Z"},
                                               {"rule_id": "storage.public-access", "resource_id": "old", "exception_id": "e2", "owner": "o", "justification": "j",
                                                "expires_at": "2026-02-01T00:00:00Z"}])
    rows = {r["resource_id"]: r for r in excepted["results"] if r["rule_id"] == "storage.public-access"}
    assert rows["new"]["status"] == "fail" and rows["new"]["exception"]["owner"] == "o" and rows["old"]["exception"] is None and excepted["summary"]["excepted"] == 1
    for kwargs, match in (({"rule_ids": ["x"]}, "unknown rule"), ({"parameters": {"everything_passes": True}}, "unknown parameters"), ({"parameters": {"stale_after_s": 0}}, "positive")):
        with pytest.raises(posture.Refused, match=match):
            posture.evaluate(v, **kwargs)


def test_replicas_all_in_one_place_fail_and_missing_facts_conclude_nothing():
    def run(edges, extra=()):
        nodes = {n.id: n for n in [Node("db", "DatabaseInstance"), Node("r1", "Replica"), Node("r2", "Replica"), Node("east", "Region"), Node("west", "Region"), *extra]}
        view = View(nodes, [{"subject_id": a, "predicate": p, "object_id": b} for a, p, b in edges])
        (answer,) = [r for r in posture.evaluate(view, rule_ids=["database.replica-elsewhere"])["results"] if r["resource_id"] == "db"]
        return answer
    replicated = [("db", "replicatesTo", "r1"), ("db", "replicatesTo", "r2")]
    same = run([*replicated, ("db", "locatedIn", "east"), ("r1", "locatedIn", "east"), ("r2", "locatedIn", "east")])
    assert same["status"] == "fail" and "all recorded in one place" in same["reason"] and "not by itself a tested failover" in same["remediation_suggestion"]
    assert [e["placements"] for e in same["evidence"]] == [["east"], ["east"], ["east"]]
    spread = run([*replicated, ("db", "locatedIn", "east"), ("r1", "locatedIn", "east"), ("r2", "locatedIn", "west")])
    assert spread["status"] == "pass" and "2 places" in spread["reason"]
    partly = run([*replicated, ("db", "locatedIn", "east"), ("r1", "locatedIn", "east")])
    assert partly["status"] == "unknown" and "1 of 3 copies have no recorded placement" in partly["reason"]      # not a pass and not a fail
    alone = run([("db", "locatedIn", "east")])
    assert alone["status"] == "unknown" and "does not show there is none" in alone["reason"]
    gone = run([*replicated, ("db", "locatedIn", "east"), ("r1", "locatedIn", "east"), ("r2", "locatedIn", "west")], extra=[Node("r2", "Replica", present=False)])
    assert gone["status"] == "fail"                                                                             # a replica no longer present does not count
    assert posture.PACK["version"] >= "2"


def test_a_deployment_asking_for_one_replica_fails_and_a_missing_or_odd_figure_concludes_nothing():
    nodes = [Node("two", "Deployment", {"spec_replicas": 2}), Node("one", "Deployment", {"spec_replicas": 1}), Node("none", "Deployment"),
             Node("text", "Deployment", {"spec_replicas": "3"}), Node("flag", "Deployment", {"spec_replicas": True}), Node("db", "DatabaseInstance")]
    out = posture.evaluate(view(nodes), rule_ids=["workload.more-than-one-replica"])
    by = {r["resource_id"]: r for r in out["results"]}
    assert set(by) == {"two", "one", "none", "text", "flag"}                                    # the database is not a deployment
    assert (by["two"]["status"], by["one"]["status"]) == ("pass", "fail") and "recorded as 1" in by["one"]["reason"]
    assert {by[k]["status"] for k in ("none", "text", "flag")} == {"unknown"}                     # a string or a flag is not read as a count
    assert "not by itself spread across hosts" in by["one"]["remediation_suggestion"] and posture.PACK["version"] == "3"
