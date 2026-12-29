"""The enterprise crosswalk names only terms that exist; release 0.2.0 terms have shapes, examples and queries that work."""
import re

import pytest
from rdflib import Graph
from rdflib.namespace import OWL, RDF

from tests.conftest import ROOT
from ucio.ns import U
from ucio.paths import ontology_dir
from ucio.query import packaged_query, select
from ucio.validation import load_data, parse_text, validate_graph
from ucio.vocab import load_vocabulary, terms

DOC = (ROOT / "docs/enterprise/ontology-crosswalk.md").read_text()
NEW = {"FailureScenario", "ResourcePlan", "CalibratedModel", "IncidentHypothesis", "OperationType", "GraphMeasure"}
MODULES = ("15-reliability", "25-service-management", "26-capacity", "29-dependencies", "30-autonomous-operations")
PREFIXES = "@prefix u: <https://example.org/ucio/core/> . @prefix ex: <https://example.org/ucio/demo/> .\n"


def examples() -> Graph:
    graph = Graph()
    for name in MODULES:
        for triple in load_data(ontology_dir() / "examples" / f"{name}.ttl"):
            graph.add(triple)
    return graph


def test_every_term_the_crosswalk_names_exists_and_the_page_says_what_is_not_done():
    defined = {t.name for t in terms()}
    named = set(re.findall(r"`u:([A-Za-z]+)`", DOC))
    assert len(named) >= 35 and named <= defined, sorted(named - defined)
    assert NEW <= named and "not serialized as RDF" in DOC and "hand-written module examples only" in DOC


def test_the_new_terms_are_additions_marked_with_their_release():
    vocabulary = load_vocabulary()
    for name in NEW:
        assert (U[name], RDF.type, OWL.Class) in vocabulary and str(vocabulary.value(U[name], U.addedIn)) == "0.2.0", name
    added = {str(s).removeprefix(str(U)) for s in vocabulary.subjects(U.addedIn, None)}
    assert NEW < added and len(added) == 23                                  # 6 classes and 17 properties, nothing else
    assert not [s for s in vocabulary.subjects(U.deprecatedIn, None) if str(vocabulary.value(s, U.deprecatedIn)) == "0.2.0"]   # nothing was deprecated


def test_the_examples_conform_to_the_new_shapes():
    data = examples()
    instances = {str(node) for name in NEW for node in data.subjects(RDF.type, U[name])}
    for name in NEW:
        assert list(data.subjects(RDF.type, U[name])), f"no example of {name}"
    assert [v.message for v in validate_graph(data).violations if v.focus_node in instances] == []


@pytest.mark.parametrize("body,message", [
    ("ex:s a u:FailureScenario ; u:tenant ex:t .", "at least one resource or failure domain that stops"),
    ("ex:s a u:FailureScenario ; u:tenant ex:t ; u:shockTarget ex:db ; u:horizonSeconds 0.0 .", "single positive number of seconds"),
    ("ex:i a u:Incident ; u:tenant ex:t . ex:h a u:IncidentHypothesis ; u:tenant ex:t ; u:hypothesisFor ex:i ; u:hypothesisShare 0.5 .", "rests on at least one record"),
    ("ex:i a u:Incident ; u:tenant ex:t . ex:h a u:IncidentHypothesis ; u:tenant ex:t ; u:hypothesisFor ex:i ; u:hypothesisShare 1.5 ; u:derivedFrom ex:f .", "share between 0 and 1"),
    ("ex:h a u:IncidentHypothesis ; u:tenant ex:t ; u:hypothesisFor ex:notAnIncident ; u:hypothesisShare 0.5 ; u:derivedFrom ex:f .", "exactly one incident"),
    ("ex:p a u:ResourcePlan ; u:tenant ex:t ; u:plansFor ex:svc .", "demand or forecast it was computed from"),
    ("ex:m a u:GraphMeasure ; u:measureName \"degree\" ; u:measureValue 1.0 ; u:derivedFrom ex:snap .", "exactly one tenant"),
    ("ex:c a u:CalibratedModel ; u:tenant ex:t ; u:calibrationState \"trusted\" ; u:fittedToOrigin u:Synthetic .", "known calibration state"),
    ("ex:c a u:CalibratedModel ; u:tenant ex:t ; u:calibrationState \"validated\" .", "synthetic or real"),
    ("ex:o a u:OperationType ; u:riskClass \"negligible\" ; u:reversible true .", "exactly one risk class"),
])
def test_the_new_shapes_reject_what_they_should(body, message):
    report = validate_graph(parse_text(PREFIXES + "ex:t a u:Tenant .\n" + body))
    assert any(message in v.message and v.suggested_repair for v in report.violations), [v.message for v in report.violations]


def test_the_new_competency_queries_answer_on_the_examples():
    graph = examples()
    for triple in load_vocabulary():
        graph.add(triple)
    ex = "https://example.org/ucio/demo/"
    hypotheses = select(graph, packaged_query("enterprise-incident-hypotheses"))
    assert [(r["hypothesis"], float(r["share"])) for r in hypotheses] == [(ex + "hypothesis-7a", 0.6), (ex + "hypothesis-7b", 0.4)]      # heaviest first
    impact = select(graph, packaged_query("enterprise-failure-scenario-impact"))
    assert [(r["stopped"], r["function"], r["state"]) for r in impact] == [(ex + "orders", ex + "accept-freight-bookings", str(U.Unavailable))]
    unvalidated = select(graph, packaged_query("enterprise-proposals-on-unvalidated-models"))
    assert [(r["proposal"], r["state"], r["origin"]) for r in unvalidated] == [(ex + "plan-0043", "calibrated", str(U.Synthetic))]
    validated = parse_text(PREFIXES + "ex:t a u:Tenant . ex:m a u:CalibratedModel ; u:tenant ex:t ; u:calibrationState \"validated\" ; u:fittedToOrigin u:Real . "
                           "ex:p a u:Proposal ; u:tenant ex:t ; u:restsOn ex:m .")
    assert select(validated, packaged_query("enterprise-proposals-on-unvalidated-models")) == []            # a validated model on real data is not listed
