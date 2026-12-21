"""The corpus scorer. The labels here were written by hand by the fixture author to exercise the arithmetic: they are
NOT an independent corpus and every label set says so (`independent: false`)."""

import copy

import pytest

from aci.quality import corpus
from tests.conftest import A, B, T

SCOPE = "111111111111/us-east-1"


def aws(kind, native_id):
    return {"provider": "aws", "native_kind": kind, "native_id": native_id, "partition": "aws", "scope": SCOPE}


def cat(kind, name):
    return {"provider": "catalog", "native_kind": f"catalog/{kind}", "native_id": name}


LABELS = {
    "schema": "aci-labels-1", "tenant_id": A, "valid_at": T("10:40"), "labelled_by": "fixture author", "independent": False,
    "method": "hand-written for the scorer's own test",
    "resource_scope": {"providers": ["aws"]},
    "resources": [aws("AWS::EC2::Instance", "i-00000000000000001"), aws("AWS::RDS::DBInstance", "db-ORDERS0000000000000000001"),
                  aws("AWS::SQS::Queue", "confirmations-queue-0001"), aws("AWS::EC2::Instance", "i-0000000000000dead")],
    "hard_dependencies": [
        {"from": cat("Microservice", "booking-api"), "to": aws("AWS::RDS::DBInstance", "db-ORDERS0000000000000000001")},
        {"from": cat("Microservice", "booking-api"), "to": aws("AWS::EC2::Instance", "i-00000000000000001")},   # not declared anywhere
    ],
}


def test_scores_recall_precision_spurious_and_unresolved(demo):
    out = corpus.score(demo.db, LABELS)
    inv, dep = out["inventory"], out["hard_dependencies"]
    assert (inv["labelled"], inv["found"], inv["recall"]) == (4, 3, 0.75)
    assert [m["native_id"] for m in inv["missed"]] == ["i-0000000000000dead"]
    assert inv["spurious_count"] > 0 and {s["provider"] for s in inv["spurious"]} == {"aws"}   # reported, not folded into recall
    assert inv["support_by_native_kind"]["AWS::EC2::Instance"] == {"labelled": 2, "found": 1}
    # Booking API has two hard claims in the graph (orders-db, confirmations queue); one of the two labels is among them
    assert (dep["labelled"], dep["true_positives"], dep["claimed_for_labelled_dependents"]) == (2, 1, 2)
    assert dep["precision"] == 0.5 and dep["recall"] == 0.5
    assert len(dep["false_positives"]) == 1 and len(dep["false_negatives"]) == 1 and dep["unresolved"] == []
    assert dep["support_by_dependent_class"] == {"Microservice": {"labelled": 2, "found": 1}}
    assert out["targets"]["inventory_recall"] == {"target": 0.99, "measured": 0.75, "met": False}


def test_result_is_not_claimable_unless_the_labels_declare_independence(demo):
    assert corpus.score(demo.db, LABELS)["claimable"] is False and "NOT an acceptance result" in corpus.score(demo.db, LABELS)["claim_note"]
    declared = {**LABELS, "independent": True, "labelled_by": "an outside reviewer", "method": "read the raw source exports"}
    out = corpus.score(demo.db, declared)
    assert out["claimable"] is True and "was not checked" in out["claim_note"]
    assert corpus.score(demo.db, {**declared, "labelled_by": ""})["claimable"] is False


def test_scoring_reads_only_and_stays_inside_the_tenant(demo):
    before = {t: demo.db.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("events", "assertions")}
    other = corpus.score(demo.db, {**LABELS, "tenant_id": B})
    assert other["inventory"]["found"] == 0 and other["hard_dependencies"]["true_positives"] == 0   # same tuples, other tenant: nothing joins
    assert len(other["hard_dependencies"]["unresolved"]) == 2
    assert {t: demo.db.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("events", "assertions")} == before


def test_empty_and_malformed_label_files(demo):
    empty = corpus.score(demo.db, {"schema": "aci-labels-1", "tenant_id": A, "valid_at": T("10:40")})
    assert empty["inventory"]["recall"] is None and empty["targets"]["hard_dependency_precision"]["met"] is None
    for bad in ({}, {**LABELS, "schema": "other"}, {**LABELS, "tenant_id": ""}, {**LABELS, "resources": "all"},
                {**LABELS, "resources": [{"provider": "aws"}]}, {**LABELS, "resources": [{**aws("k", "i"), "name": "x"}]},
                {**LABELS, "hard_dependencies": [{"from": cat("Microservice", "booking-api")}]}):
        with pytest.raises(corpus.LabelError):
            corpus.score(demo.db, copy.deepcopy(bad))
