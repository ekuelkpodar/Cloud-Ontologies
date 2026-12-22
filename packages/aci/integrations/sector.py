"""The sector package: a versioned list of the identifiers, shapes and event contracts a sector application builds on.

The package adds one class and three links (`ontology/sectors/sector.ttl`). Everything else it names is a core term or
an existing contract, referenced by path and digest, so a sector application copies no provider logic.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF

from ucio import __version__ as UCIO_VERSION

PACKAGE_VERSION = "ucio-sector-0.1.0"
SECTOR_NS = "https://example.org/ucio/sector/"
CORE_NS = "https://example.org/ucio/core/"
FILES = ("ontology/sectors/sector.ttl", "ontology/sectors/sector-shapes.ttl", "ontology/sectors/examples/freight.ttl")
CONTRACTS = ("packages/contracts/schemas/ingestion-envelope.schema.json", "packages/contracts/schemas/outbox-event.schema.json")
LINKS = {  # what a sector application links, and with which term
    "organization → sector": "us:operatesIn", "business service → sector": "us:servesSector", "requirement → sector": "us:appliesToSector",
    "business service → owner": "u:ownedBy", "assessment → subject": "u:assesses", "assessment → requirement": "u:mapsToRequirement",
    "assessment → evidence": "u:supportedByEvidence", "requirement → organization (reviewed)": "u:Applicability",
}


def _sha(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def load(root: Path) -> tuple[Graph, Graph, Graph]:
    """(vocabulary, shapes, example) of the sector extension."""
    graphs = []
    for name in FILES:
        graph = Graph()
        graph.parse(root / name, format="turtle")
        graphs.append(graph)
    return graphs[0], graphs[1], graphs[2]


def package(root: Path, contract_text: dict[str, str] | None = None) -> dict:
    """`contract_text` gives the content of a contract file that is being generated in the same run, so the manifest
    names the digest of what is about to be written rather than of what is on disk."""
    def contract_digest(name: str) -> str:
        if contract_text and name in contract_text:
            return "sha256:" + hashlib.sha256(contract_text[name].encode()).hexdigest()
        return _sha(root / name)

    vocabulary, _, _ = load(root)
    own = sorted(str(s) for kind in (OWL.Class, OWL.ObjectProperty) for s in vocabulary.subjects(RDF.type, kind) if str(s).startswith(SECTOR_NS))
    referenced = sorted({str(o) for o in vocabulary.objects() if str(o).startswith(CORE_NS)})
    namespaces = sorted({str(term).rsplit("/", 1)[0] + "/" for triple in vocabulary for term in triple if str(term).startswith("https://example.org/ucio/")})
    return {"package": "ucio-sector", "version": PACKAGE_VERSION, "requires": {"ucio-core": UCIO_VERSION},
            "identifiers": {"defined_here": own, "core_terms_used": referenced,
                            "sectors": sorted(str(s) for s in vocabulary.subjects(RDF.type, URIRef(SECTOR_NS + "Sector")))},
            "mappings": LINKS,
            "files": [{"path": name, "sha256": _sha(root / name)} for name in FILES],
            "event_contracts": [{"path": name, "sha256": contract_digest(name)} for name in CONTRACTS],
            "provider_logic": {"provider_namespaces_referenced": [n for n in namespaces if "/provider" in n],
                               "note": "None: resources reach a sector application already mapped to core classes by the provider packs."},
            "status": "fixture-tested", "note": "One synthetic example. No sector's real requirements are encoded."}
