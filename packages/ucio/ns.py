"""Namespaces. The base is replaceable: nothing else hard-codes the host."""

from __future__ import annotations

from rdflib import Namespace
from rdflib.namespace import DCTERMS, OWL, PROV, RDF, RDFS, SH, SKOS, SOSA, XSD

BASE = "https://example.org/ucio/"
U = Namespace(BASE + "core/")  # stable term IRIs (classes, predicates, code lists)
SHAPE = Namespace(BASE + "shape/")
PROVIDER = Namespace(BASE + "provider/")
MODULE = Namespace(BASE + "module/")
RELEASE = Namespace(BASE + "release/")
INSTANCE = Namespace(BASE + "id/")  # opaque instance IRIs
ASSERTION = Namespace(BASE + "assertion/")
GRAPH = Namespace(BASE + "graph/")
DEMO = Namespace(BASE + "demo/")  # fixture aliases only

PREFIXES = {
    "u": U, "ush": SHAPE, "up": PROVIDER, "ex": DEMO, "uid": INSTANCE, "ua": ASSERTION,
    "prov": PROV, "sosa": SOSA, "skos": SKOS, "owl": OWL, "rdfs": RDFS, "rdf": RDF,
    "xsd": XSD, "sh": SH, "dcterms": DCTERMS,
}


def bind_all(graph):
    for prefix, namespace in PREFIXES.items():
        graph.bind(prefix, namespace, override=True)
    return graph


SPARQL_PREFIXES = "".join(f"PREFIX {p}: <{n}>\n" for p, n in PREFIXES.items())
