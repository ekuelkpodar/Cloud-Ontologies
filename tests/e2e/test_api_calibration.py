"""Calibration over HTTP: recorded for the caller's tenant, labelled by where its data came from."""
import pytest

from aci.twin import calibrate as C
from aci.twin.config import apply_overrides, reference_config
from tests.conftest import auth
from tests.unit.test_twin_calibration import TRUE

OPERATOR, ANALYST, RIVAL = auth("demo-freight-operator"), auth("demo-freight-analyst"), auth("demo-rival-operator")


@pytest.fixture(scope="module")
def dataset():
    return C.generate_observations(apply_overrides(reference_config(), TRUE), seed=2)


def test_a_calibration_run_is_recorded_validated_and_still_gated_because_its_data_is_generated(api, dataset):
    made = api.post("/v1/twin/calibrations", json={"dataset": dataset}, headers=OPERATOR)
    assert made.status_code == 201, made.text
    model = made.json()
    assert model["state"] == "validated" and model["data_origin"] == "generated" and model["heldout"]["passed"] is True
    assert model["created_by"] == "operator@demo-freight" and model["report"]["validation"]["p95_relative_error_max"] < 0.2
    listed = api.get("/v1/twin/models", headers=ANALYST).json()
    assert [m["model_id"] for m in listed["items"]] == [model["model_id"]]
    one = api.get(f"/v1/twin/models/{model['model_id']}", params={"arrival_rate_rps": 50, "api_pods": 4}, headers=ANALYST).json()
    assert one["gate"] == {"high_risk_recommendations_allowed": False, "reasons": ["the model was fitted to generated data, not to measurements"]}
    assert api.get(f"/v1/twin/models/{model['model_id']}", headers=RIVAL).status_code == 404
    assert api.get("/v1/twin/models", headers=RIVAL).json()["items"] == []
    assert api.get("/v1/twin/reference", headers=ANALYST).json()["calibration"]["status"] == "uncalibrated-synthetic"      # the shipped defaults are untouched


def test_refusals(api, dataset):
    assert api.post("/v1/twin/calibrations", json={"dataset": dataset}, headers=ANALYST).status_code == 403
    assert api.post("/v1/twin/calibrations", json={"dataset": dataset}).status_code == 401
    lying = dict(dataset, origin="measured")
    refused = api.post("/v1/twin/calibrations", json={"dataset": lying}, headers=OPERATOR)
    assert refused.status_code == 422 and "not measured" in refused.json()["detail"]
    for bad in ({"dataset": {}}, {"dataset": dataset, "seeds": 500}, {"dataset": dataset, "tenant": "demo-rival"}, {}):
        assert api.post("/v1/twin/calibrations", json=bad, headers=OPERATOR).status_code == 422, list(bad)
    assert api.get("/v1/twin/models/nothing", headers=ANALYST).status_code == 404
