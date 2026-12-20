"""Bounded, deterministic entailment (brief §5.5).

Documented subset (rule ids follow the W3C RDFS / OWL 2 RL rule names):

    rdfs9    x rdf:type C, C rdfs:subClassOf D        =>  x rdf:type D
    rdfs7    x p y, p rdfs:subPropertyOf q            =>  x q y
    rdfs2    x p y, p rdfs:domain C                   =>  x rdf:type C
    rdfs3    x p y, p rdfs:range C, y is an IRI       =>  y rdf:type C
    prp-inv  x p y, p owl:inverseOf q (either way)    =>  y q x
    prp-symp x p y, p a owl:SymmetricProperty         =>  y p x
    cax-dw   x rdf:type C, x rdf:type D, C owl:disjointWith D  =>  inconsistency (reported, not asserted)

Nothing else is entailed: no owl:sameAs propagation, no transitivity (u:dependsOn is
deliberately not transitive), no closed-world conclusions. An absent fact stays unknown.

Asserted and inferred triples are kept in separate graphs. Every inferred triple
carries a derivation (rule id, rule-set version, premise triples), so conclusions can
be retracted by recomputing when a premise expires. tests/semantic/test_reasoning.py
cross-checks this engine against the `owlrl` OWL 2 RL implementation.
"""

from __future__ import annotations

from dataclasses import dataclass

from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from .ns import bind_all

RULESET_VERSION = "ucio-rl-subset/1.0.0"
Triple = tuple


@dataclass(frozen=True)
class Derivation:
    triple: Triple
    rule: str
    premises: tuple[Triple, ...]
    ruleset: str = RULESET_VERSION


@dataclass
class Entailment:
    inferred: Graph
    derivations: dict[Triple, Derivation]
    inconsistencies: list[dict]

    def explain(self, triple: Triple) -> Derivation | None:
        return self.derivations.get(triple)


def _closure(schema: Graph, prop) -> dict:
    direct: dict = {}
    for s, o in schema.subject_objects(prop):
        if isinstance(s, URIRef) and isinstance(o, URIRef) and s != o:
            direct.setdefault(s, set()).add(o)
    closed: dict = {}
    for start in direct:
        seen, stack = set(), list(direct[start])
        while stack:
            node = stack.pop()
            if node in seen or node == start:
                continue
            seen.add(node)
            stack.extend(direct.get(node, ()))
        closed[start] = seen
    return closed


def entail(data: Graph, schema: Graph) -> Entailment:
    """Compute inferred triples for `data` under `schema`. Neither input is modified."""
    sub_class = _closure(schema, RDFS.subClassOf)
    sub_prop = _closure(schema, RDFS.subPropertyOf)
    domains: dict = {}
    ranges: dict = {}
    for p, c in schema.subject_objects(RDFS.domain):
        domains.setdefault(p, set()).add(c)
    for p, c in schema.subject_objects(RDFS.range):
        if str(c).startswith("http://www.w3.org/2001/XMLSchema#"):
            continue
        ranges.setdefault(p, set()).add(c)
    inverses: dict = {}
    for p, q in schema.subject_objects(OWL.inverseOf):
        inverses.setdefault(p, set()).add(q)
        inverses.setdefault(q, set()).add(p)
    symmetric = set(schema.subjects(RDF.type, OWL.SymmetricProperty))

    known: set = set(data)
    derivations: dict[Triple, Derivation] = {}
    frontier = sorted(known)

    def add(triple, rule, premises):
        if triple not in known:
            known.add(triple)
            derivations[triple] = Derivation(triple, rule, tuple(premises))
            new.append(triple)

    while frontier:
        new: list = []
        for s, p, o in frontier:
            t = (s, p, o)
            if p == RDF.type:
                for parent in sorted(sub_class.get(o, ())):
                    add((s, RDF.type, parent), "rdfs9", [t])
                continue
            for q in sorted(sub_prop.get(p, ())):
                add((s, q, o), "rdfs7", [t])
            for c in sorted(domains.get(p, ())):
                add((s, RDF.type, c), "rdfs2", [t])
            if isinstance(o, URIRef):
                for c in sorted(ranges.get(p, ())):
                    add((o, RDF.type, c), "rdfs3", [t])
                for q in sorted(inverses.get(p, ())):
                    add((o, q, s), "prp-inv", [t])
                if p in symmetric:
                    add((o, p, s), "prp-symp", [t])
        frontier = sorted(new)

    inferred = bind_all(Graph())
    for triple in derivations:
        inferred.add(triple)

    disjoint = set()
    for c, d in schema.subject_objects(OWL.disjointWith):
        disjoint.add((c, d))
        disjoint.add((d, c))
    types: dict = {}
    for s, p, o in known:
        if p == RDF.type:
            types.setdefault(s, set()).add(o)
    inconsistencies = []
    for node, classes in sorted(types.items()):
        for c, d in sorted(disjoint):
            if c in classes and d in classes and str(c) < str(d):
                inconsistencies.append({"rule": "cax-dw", "node": str(node), "classes": [str(c), str(d)],
                                        "message": f"{node} is typed with disjoint classes {c} and {d}"})
    return Entailment(inferred, derivations, inconsistencies)
