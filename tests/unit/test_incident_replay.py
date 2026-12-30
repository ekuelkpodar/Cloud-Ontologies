"""The incident replay: generated cases with a known injected condition, and the blind spots reported apart."""
import json

from aci.governance import incident_eval as ev
from aci.governance import runbooks
from tests.conftest import ROOT


def test_each_generated_case_carries_its_label_and_is_reproducible():
    for kind in [*ev.CASES, *ev.BLIND_SPOTS]:
        a, b = ev.make_case(kind, 3), ev.make_case(kind, 3)
        assert a["before"].key == b["before"].key and a["after"].key == b["after"].key and a["symptoms"] == b["symptoms"]
        assert set(a["symptoms"]) <= set(runbooks.SYMPTOMS)
    assert ev.make_case("recent_change", 3)["before"].key != ev.make_case("recent_change", 3)["after"].key
    assert ev.make_case("two_causes", 3)["injected"] == ["dependency_unavailable", "insufficient_ready_capacity"]
    assert not set(ev.DEVELOPMENT_SEEDS) & set(ev.HELD_OUT_SEEDS)


def test_a_small_replay_scores_what_it_says_and_keeps_blind_spots_out_of_accuracy():
    out = ev.evaluate(ev.DEVELOPMENT_SEEDS[:3])
    assert out["generated_not_observed"] is True and out["cases"] == 3 * len(ev.CASES)              # blind spots are not in the denominator
    assert out["per_case"]["symptom_only"]["outcomes"] == {"abstain": 3} and out["per_case"]["cause_out_of_scope"]["leadings"] == {"None": 3}
    assert out["false_attributions"] == 0 and out["cases_without_a_cause_in_scope"] == 9
    for spot in out["known_blind_spots"].values():
        assert spot["cause_missed"] == spot["cases"] == 3 and spot["named_something_else"] == 0      # missed, and nothing else blamed
    assert any("NOT EVALUATED" in line for line in out["limits"]) and any("by construction" in line for line in out["limits"])


def test_the_committed_result_is_the_held_out_run_and_claims_nothing_about_real_incidents():
    committed = json.loads((ROOT / "docs/enterprise/benchmarks/incident-replay.json").read_text())
    assert committed["split"] == "held-out" and committed["seeds"] == [ev.HELD_OUT_SEEDS[0], ev.HELD_OUT_SEEDS[-1]] and committed["generated_not_observed"] is True
    assert committed["cases"] == len(ev.CASES) * len(ev.HELD_OUT_SEEDS) and set(committed["known_blind_spots"]) == set(ev.BLIND_SPOTS)
    fresh = ev.evaluate(ev.HELD_OUT_SEEDS[:5])
    for kind, row in fresh["per_case"].items():                                                    # the same code still gives the committed answers on a sample
        assert row["leading_correct"] / row["cases"] == committed["per_case"][kind]["leading_correct"] / committed["per_case"][kind]["cases"], kind
    report = json.loads((ROOT / "docs/enterprise/benchmarks/report.json").read_text())
    target = next(r for r in report["results"] if r["id"] == "target.incident_recommendation_accuracy")
    assert target["status"] == "NOT EVALUATED" and "not scored against this" in target["needed"]
