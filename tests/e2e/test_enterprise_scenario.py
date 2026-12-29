"""The enterprise end-to-end walk (brief §8) as one repeatable test on the synthetic estate."""
import sys

import pytest

from tests.conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import enterprise_scenario  # noqa: E402


@pytest.mark.slow
def test_the_walk_runs_every_step_and_labels_what_it_did_not_do():
    report = enterprise_scenario.walk()
    steps = {s["step"]: s for s in report["steps"]}
    assert sorted(steps) == list(range(1, 16)) and report["data_label"] == "synthetic" and report["execution"] == "simulated executor only"
    assert report["summary"]["not done"] == 0
    assert all(s["status"] == "done" or s["missing"] for s in report["steps"])                       # a partly done step says what is missing
    assert steps[5]["facts"]["findings"] > steps[5]["facts"]["after_declaring_the_change_expected"] and steps[5]["facts"]["authorizes_change"] is False
    assert steps[7]["facts"]["heldout_passed"] is True and steps[7]["facts"]["high_risk_recommendations_allowed"] is False     # validated on generated data, still gated
    assert steps[8]["facts"]["booking_service_impacted"] and steps[8]["facts"]["executes_nothing"] is True
    assert steps[9]["facts"]["status"] == "plan" and steps[9]["facts"]["hard_constraints_relaxed"] is False and steps[9]["facts"]["creates_proposal"] is False
    assert "Not a compliance statement" in steps[10]["facts"]["note"] and steps[10]["facts"]["posture"]["unknown"] > 0
    assert steps[11]["status"] == "partly" and steps[11]["facts"]["outcome"] == "abstain" and steps[11]["facts"]["runbook"] is None and steps[11]["facts"]["executes_nothing"] is True
    assert report["summary"]["done"] >= 9
    twelve = steps[12]["facts"]
    assert twelve["default_mode_gives_advice_only"] == "advise_only" and twelve["proposer_approving_own_change"] == 403
    assert twelve["denied_state"] == "denied" and twelve["denied_because"] and twelve["approved_state"] == "succeeded"
    assert steps[13]["facts"]["executor_calls"] == 1 and steps[13]["facts"]["replay_repeats_nothing"] is True          # the denied plan never reached the executor
    fourteen = steps[14]["facts"]
    assert fourteen["observed_state_unchanged"] and fourteen["rival_inventory_unchanged"] and fourteen["rival_sees_decision"] == fourteen["rival_sees_incident"] == 404
    assert fourteen["timeline"][-1] == "succeeded" and fourteen["production_execution"].startswith("not available")
    text = enterprise_scenario.markdown(report)
    assert "**synthetic**" in text and "| 15 |" in text
