"""A proposal records what stands behind its prediction (W04): the calibration gate's answer at proposal time."""
import pytest
from fastapi.testclient import TestClient

from aci.api.app import create_app
from tests.e2e.test_api_ops import ANALYST, OPERATOR, QUIET, run


@pytest.fixture(scope="module")
def app():
    return TestClient(create_app(load_demo=True))


def test_a_proposal_records_that_its_prediction_is_uncalibrated(app):
    snap = app.post("/v1/snapshots", json={"name": "basis"}, headers=ANALYST).json()
    sc = app.post("/v1/scenarios", json={"name": "basis", "snapshot_id": snap["snapshot_id"]}, headers=ANALYST).json()
    evidence = run(app, sc, controller="fixed", seed=1, overrides=QUIET | {"api.ready_pods": 5})
    made = app.post("/v1/proposals", json={"scenario_id": sc["scenario_id"], "experiment_id": evidence["experiment_id"], "to": 5}, headers=OPERATOR)
    assert made.status_code in (200, 201), made.text
    basis = made.json()["model_basis"]
    assert basis["supports_change_outside_simulation"] is False and basis["model_state"] == "uncalibrated" and basis["model_id"] is None
    assert basis["checked_at"]["api_pods"] == 5 and basis["checked_at"]["arrival_rate_rps"] > 0
    assert "the model is uncalibrated, not validated" in basis["reasons"] and "not evidence about a real system" in basis["meaning"]
    again = app.get(f"/v1/proposals/{made.json()['proposal_id']}", headers=OPERATOR).json()
    assert again["model_basis"] == basis                                     # recorded once, not recomputed on read
