#!/usr/bin/env python3
"""Opt-in, network: check that every W3C / CoCoOn term in ontology/mappings/alignments.ttl is declared in the
vocabulary published at its namespace, and is not marked deprecated there. Reads public vocabulary documents only.
Not part of `make ci` (the default suite stays offline). Exit 0 when every checked term is declared, 1 otherwise.
FOCUS, OpenTelemetry, TOSCA and STIX publish no RDF vocabulary, so they are listed as not checkable here."""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

import rdflib
from rdflib import OWL, RDF

DOCUMENTS = {"http://www.w3.org/ns/prov#": "https://www.w3.org/ns/prov", "http://www.w3.org/ns/dcat#": "https://www.w3.org/ns/dcat",
             "http://www.w3.org/ns/sosa/": "https://www.w3.org/ns/sosa/", "https://w3id.org/cocoon/v1.0#": "https://w3id.org/cocoon/v1.0"}
TARGET = rdflib.URIRef("https://example.org/ucio/alignment/target")


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    alignments = rdflib.Graph().parse(root / "ontology/mappings/alignments.ttl")
    cache: dict[str, rdflib.Graph] = {}
    failed = False
    for term in sorted({str(o) for o in alignments.objects(None, TARGET)}):
        ns = next((n for n in DOCUMENTS if term.startswith(n)), None)
        if ns is None:
            print(f"not checkable  {term}  (no RDF vocabulary is published for it)")
            continue
        if ns not in cache:
            request = urllib.request.Request(DOCUMENTS[ns], headers={"Accept": "text/turtle"})
            with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - fixed https URLs above
                cache[ns] = rdflib.Graph().parse(data=response.read(), format="turtle")
        vocab, ref = cache[ns], rdflib.URIRef(term)
        types = sorted(str(t).rsplit("#", 1)[-1] for t in vocab.objects(ref, RDF.type))
        deprecated = vocab.value(ref, OWL.deprecated)
        ok = bool(types) and not (deprecated is not None and str(deprecated).lower() == "true")
        failed |= not ok
        print(f"{'declared' if ok else 'MISSING OR DEPRECATED':13}  {term}  {types}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
