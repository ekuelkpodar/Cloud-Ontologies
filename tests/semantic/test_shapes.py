"""M1 gate: positive fixtures pass; negative fixtures are rejected for the intended reason."""

import pytest
import yaml

from ucio.paths import fixtures_dir, ontology_dir
from ucio.validation import load_data, parse_text, validate_graph, validate_two_phase

CASES = yaml.safe_load((fixtures_dir() / "invalid" / "semantic-cases.yaml").read_text())


def test_positive_fixture_conforms_in_both_phases():
    report, entailment = validate_two_phase(load_data(ontology_dir() / "examples" / "freight-booking.ttl"))
    assert report.conforms, [v.message for v in report.violations]
    assert report.phases == ["asserted", "inference", "asserted+inferred"]
    assert entailment is not None and len(entailment.inferred) > 0


def test_valid_claim_alone_conforms():
    data = parse_text(CASES["prefixes"] + CASES["base"] + CASES["valid_claim"])
    report, _ = validate_two_phase(data)
    assert report.conforms, [v.message for v in report.violations]


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["name"])
def test_negative_fixture_rejected_for_the_intended_reason(case):
    data = parse_text(CASES["prefixes"] + CASES["base"] + case["body"])
    report, _ = validate_two_phase(data)
    assert not report.conforms
    expect = case["expect"]
    if expect["phase"] == "inconsistency":
        assert any(expect["message"] in i["message"] for i in report.inconsistencies), report.inconsistencies
        return
    matching = [v for v in report.violations
                if expect["message"] in v.message and v.phase == expect["phase"]
                and ("path" not in expect or (v.path or "").endswith(expect["path"]))]
    assert matching, [(v.phase, v.path, v.message) for v in report.violations]
    for violation in matching:
        assert violation.severity == "Violation" and violation.focus_node and violation.suggested_repair


def test_validation_runs_before_inference_so_types_cannot_be_masked():
    case = next(c for c in CASES["cases"] if c["name"] == "endpoint-type-only-inferable")
    data = parse_text(CASES["prefixes"] + CASES["base"] + case["body"])
    report, entailment = validate_two_phase(data)
    assert not report.conforms and report.phases == ["asserted"] and entailment is None


def test_report_is_machine_readable():
    case = CASES["cases"][0]
    report = validate_graph(parse_text(CASES["prefixes"] + CASES["base"] + case["body"]))
    doc = report.as_dict()
    assert doc["conforms"] is False
    assert {"focus_node", "path", "severity", "message", "suggested_repair", "shape", "phase"} <= set(doc["violations"][0])


def test_bounded_payload_size_is_enforced(monkeypatch):
    import ucio.validation as validation
    monkeypatch.setattr(validation, "MAX_TRIPLES", 3)
    with pytest.raises(ValueError, match="bounded validation size"):
        validate_graph(parse_text(CASES["prefixes"] + CASES["base"]))
