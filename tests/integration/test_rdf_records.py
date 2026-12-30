"""Stored enterprise records as RDF: they conform to the shapes and the release 0.2.0 queries answer on them."""
import json

import pytest
from fastapi.testclient import TestClient
from rdflib import RDF

from aci.api.app import create_app
from aci.graph.rdf import ID, U, to_rdf
from aci.graph.rdf_records import records_to_rdf
from aci.graph.view import GraphView
from aci.twin import calibrate
from tests.conftest import A, B, Ids
from tests.e2e.test_api_ops import ANALYST, OPERATOR, QUIET, run
from ucio.query import packaged_query, select
from ucio.validation import validate_two_phase
from ucio.vocab import load_vocabulary

NOW, EARLIER = "2026-01-01T10:40:00Z", "2026-01-01T09:00:00Z"


@pytest.fixture(scope="module")
def world():
    app = create_app(load_demo=True)
    api, db, ids = TestClient(app), app.state.aci.db, Ids()
    assert api.post("/v1/findings/structural/scans", json={"baseline_valid_at": EARLIER}, headers=OPERATOR).status_code == 201
    incident = api.post("/v1/incidents", json={"service_id": ids.booking, "started_at": "2026-01-01T10:30:00Z", "symptoms": ["saturation"], "baseline_valid_at": EARLIER},
                        headers=OPERATOR).json()
    # a calibration run on generated data, recorded straight in the registry, then a proposal made while it is the tenant's newest model
    db.insert("twin_models", {"tenant_id": A, "model_id": "m_generated1", "state": "calibrated", "data_origin": "generated", "dataset_digest": "sha256:" + "0" * 64,
                              "created_at": "2026-01-01T10:00:00.000000Z", "created_by": "test", "document": json.dumps({"state": "calibrated", "data": {"origin": "generated"}}),
                              "heldout": None})
    assert calibrate.get(db, A, "m_generated1")["state"] == "calibrated"
    snap = api.post("/v1/snapshots", json={"name": "rdf"}, headers=ANALYST).json()
    sc = api.post("/v1/scenarios", json={"name": "rdf", "snapshot_id": snap["snapshot_id"]}, headers=ANALYST).json()
    evidence = run(api, sc, controller="fixed", seed=1, overrides=QUIET | {"api.ready_pods": 5})
    proposal = api.post("/v1/proposals", json={"scenario_id": sc["scenario_id"], "experiment_id": evidence["experiment_id"], "to": 5}, headers=OPERATOR).json()
    assert proposal["model_basis"]["model_id"] == "m_generated1" and proposal["model_basis"]["supports_change_outside_simulation"] is False
    return {"db": db, "incident": incident, "proposal": proposal}


def test_records_conform_and_the_queries_answer_on_them(world):
    db = world["db"]
    records, counts = records_to_rdf(db, A, NOW)
    assert counts["findings"] >= 1 and counts["incidents"] == 1 and counts["models"] == 1 and counts["proposals"] == 1 and counts["proposals_resting_on_a_model"] == 1
    assert counts["hypotheses"] == 2 and counts["hypotheses_without_a_record"] == 1          # the one that rests only on the stated symptom is left out
    assert counts["operation_types"] == 1
    graph = to_rdf(GraphView(db, A, NOW))
    for triple in records:
        graph.add(triple)
    report, _ = validate_two_phase(graph)
    assert report.conforms, [(v.focus_node, v.message) for v in report.violations]
    for triple in load_vocabulary():
        graph.add(triple)
    incident = str(ID[world["incident"]["incident_id"]])
    rows = select(graph, packaged_query("enterprise-incident-hypotheses"))
    assert {r["incident"] for r in rows} == {incident} and [float(r["share"]) for r in rows] == sorted((float(r["share"]) for r in rows), reverse=True)
    assert all(r["record"].startswith(str(ID)) for r in rows) and len({r["hypothesis"] for r in rows}) == 2
    unvalidated = select(graph, packaged_query("enterprise-proposals-on-unvalidated-models"))
    assert [(r["proposal"], r["state"], r["origin"]) for r in unvalidated] == [(str(ID[world["proposal"]["proposal_id"]]), "calibrated", str(U.Synthetic))]
    assert select(graph, packaged_query("enterprise-failure-scenario-impact")) == []        # scenarios are computed on request and not stored, so nothing is projected


def test_another_tenant_and_an_earlier_time_see_none_of_it(world):
    db = world["db"]
    other, counts = records_to_rdf(db, B, NOW)
    assert {k: v for k, v in counts.items() if k != "operation_types"} == dict.fromkeys([k for k in counts if k != "operation_types"], 0)
    assert not list(other.subjects(RDF.type, U.Incident)) and world["incident"]["incident_id"] not in other.serialize(format="nt")
    before, earlier = records_to_rdf(db, A, EARLIER)
    assert earlier["incidents"] == earlier["findings"] == earlier["models"] == earlier["proposals"] == 0 and not list(before.subjects(RDF.type, U.Proposal))
