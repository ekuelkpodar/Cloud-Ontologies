"""OWL RL subset entailment, separation of asserted/inferred, derivations, retraction, owlrl cross-check."""

import owlrl
from rdflib import Graph
from rdflib.namespace import PROV, RDF

from ucio.ns import DEMO as EX
from ucio.ns import U
from ucio.paths import ontology_dir
from ucio.reasoning import RULESET_VERSION, entail
from ucio.validation import load_data
from ucio.vocab import load_vocabulary

EXAMPLE = ontology_dir() / "examples" / "freight-booking.ttl"


def test_subclass_entailment_and_separation_of_graphs():
    data = load_data(EXAMPLE)
    before = set(data)
    result = entail(data, load_vocabulary())
    assert set(data) == before  # asserted graph untouched
    assert (EX.orders, RDF.type, U.Resource) in result.inferred
    assert (EX.orders, RDF.type, U.Resource) not in data
    assert (EX["orders-replica-a"], RDF.type, U.DatabaseInstance) in result.inferred
    assert not (set(result.inferred) & before)


def test_every_inferred_triple_has_rule_version_and_premises():
    result = entail(load_data(EXAMPLE), load_vocabulary())
    for triple in result.inferred:
        derivation = result.explain(triple)
        assert derivation and derivation.rule in {"rdfs9", "rdfs7", "rdfs2", "rdfs3", "prp-inv", "prp-symp"}
        assert derivation.premises and derivation.ruleset == RULESET_VERSION
    # sub-property: u:consumer ⊑ u:assertionSubject
    assert result.explain((EX.claim42, U.assertionSubject, EX.booking)).rule == "rdfs7"


def test_domain_can_imply_a_type():
    data = Graph()
    data.add((EX.cX, U.consumer, EX.booking))
    result = entail(data, load_vocabulary())
    assert (EX.cX, RDF.type, U.DependencyAssertion) in result.inferred
    assert (EX.cX, RDF.type, PROV.Entity) in result.inferred  # chained through subclass rules


def test_inverse_is_entailed_only_where_declared():
    data = Graph()
    data.add((EX.pod, U.partOf, EX.rs))
    data.add((EX.booking, U.dependsOn, EX.orders))
    result = entail(data, load_vocabulary())
    assert (EX.rs, U.hasPart, EX.pod) in result.inferred
    assert not list(result.inferred.triples((EX.orders, None, EX.booking)))


def test_depends_on_is_not_transitive():
    data = Graph()
    data.add((EX.a, U.dependsOn, EX.b))
    data.add((EX.b, U.dependsOn, EX.c))
    result = entail(data, load_vocabulary())
    assert (EX.a, U.dependsOn, EX.c) not in result.inferred


def test_conclusions_are_retracted_when_a_premise_is_removed():
    data = load_data(EXAMPLE)
    vocabulary = load_vocabulary()
    with_premise = entail(data, vocabulary)
    assert (EX.claim42, U.assertionObject, EX.orders) in with_premise.inferred
    data.remove((EX.claim42, U.provider, EX.orders))  # premise expires
    without = entail(data, vocabulary)
    assert (EX.claim42, U.assertionObject, EX.orders) not in without.inferred


def test_open_world_absent_owner_is_not_a_negative_fact():
    data = load_data(EXAMPLE)
    result = entail(data, load_vocabulary())
    # analytics has no owner record: nothing is inferred either way.
    assert not list(data.triples((EX.analytics, U.ownedBy, None)))
    assert not list(result.inferred.triples((EX.analytics, U.ownedBy, None)))


def test_cross_check_against_owlrl_implementation():
    """Our bounded subset must be sound w.r.t. a full OWL 2 RL closure, and complete for class membership."""
    data = load_data(EXAMPLE)
    vocabulary = load_vocabulary()
    ours = entail(data, vocabulary)
    closure = Graph()
    for triple in vocabulary:
        closure.add(triple)
    for triple in data:
        closure.add(triple)
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics, axiomatic_triples=False, datatype_axioms=False).expand(closure)
    missing = [t for t in ours.inferred if t not in closure]
    assert not missing, missing[:5]  # soundness
    subjects = set(data.subjects())
    ucio_types_owlrl = {(s, o) for s, o in closure.subject_objects(RDF.type) if s in subjects and str(o).startswith(str(U))}
    merged_types = {(s, o) for s, o in data.subject_objects(RDF.type)} | {(s, o) for s, o in ours.inferred.subject_objects(RDF.type)}
    assert {t for t in ucio_types_owlrl if t not in merged_types} == set()  # completeness for UCIO class membership
