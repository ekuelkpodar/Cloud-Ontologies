"""Load the versioned vocabulary and expose a searchable term index and relation registry."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import cast

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS
from rdflib.term import Identifier, Node

from .ns import BASE, U, bind_all
from .paths import ontology_dir

VOCAB_DIRS = ("core", "modules", "providers")


def _parse_dir(graph: Graph, directory: Path) -> list[Path]:
    files = sorted(directory.glob("*.ttl"))
    for path in files:
        graph.parse(path, format="turtle")  # local files only; nothing is dereferenced
    return files


@lru_cache(maxsize=4)
def _load(root: str) -> tuple[Graph, tuple[str, ...]]:
    graph = bind_all(Graph())
    files: list[Path] = []
    for sub in VOCAB_DIRS:
        files += _parse_dir(graph, Path(root) / sub)
    files.append(Path(root) / "mappings" / "alignments.ttl")
    graph.parse(files[-1], format="turtle")
    return graph, tuple(str(f) for f in files)


def load_vocabulary(root: Path | None = None) -> Graph:
    """Vocabulary graph (core + modules + providers + alignments). Treat as read-only."""
    return _load(str(root or ontology_dir()))[0]


def vocabulary_files(root: Path | None = None) -> list[Path]:
    return [Path(p) for p in _load(str(root or ontology_dir()))[1]]


@lru_cache(maxsize=4)
def _load_shapes(root: str) -> Graph:
    graph = bind_all(Graph())
    _parse_dir(graph, Path(root) / "shapes")
    return graph


def load_shapes(root: Path | None = None) -> Graph:
    return _load_shapes(str(root or ontology_dir()))


@dataclass
class Term:
    iri: str
    name: str
    kind: str  # class | relation | property | individual
    label: str
    definition: str
    domain_number: str | None = None
    parents: list[str] = field(default_factory=list)
    deprecated: bool = False
    successor: str | None = None
    examples: list[str] = field(default_factory=list)
    registry: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def _short(iri) -> str:
    text = str(iri)
    return text[len(str(U)):] if text.startswith(str(U)) else text


def _one(graph: Graph, s, p) -> str | None:
    value = graph.value(s, p)
    return str(value) if value is not None else None


REGISTRY_FIELDS = {
    "expected_source": U.expectedSource, "expected_target": U.expectedTarget, "evidence_rule": U.evidenceRule,
    "temporal_scope": U.temporalScope, "projection_name": U.projectionName, "inference_behavior": U.inferenceBehavior,
}


@lru_cache(maxsize=4)
def _terms(root: str) -> tuple[Term, ...]:
    g = _load(root)[0]
    terms: dict[str, Term] = {}
    subjects: set[Identifier] = {s for s in g.subjects() if isinstance(s, URIRef) and str(s).startswith(BASE + "core/")}
    # every subject rdflib stores is an Identifier (IRI or blank node); the stubs only promise the Node base class
    subjects |= cast("set[Identifier]", {s for s in g.subjects(RDF.type, U.ProviderService)} | {s for s in g.subjects(RDF.type, U.CloudProvider)})
    for s in sorted(subjects):
        types = set(g.objects(s, RDF.type))
        if OWL.Class in types:
            kind = "class"
        elif U.RegisteredRelation in types:
            kind = "relation"
        elif types & {OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty}:
            kind = "property"
        elif types:
            kind = "individual"
        else:
            continue
        registry = {}
        for key, prop in REGISTRY_FIELDS.items():
            value = g.value(s, prop)
            if value is not None:
                registry[key] = _short(value)
        inverse = g.value(s, OWL.inverseOf)
        if inverse is not None:
            registry["inverse"] = _short(inverse)
        terms[str(s)] = Term(
            iri=str(s), name=_short(s) if str(s).startswith(str(U)) else str(s).rsplit("/", 1)[-1], kind=kind,
            label=_one(g, s, RDFS.label) or _short(s), definition=_one(g, s, SKOS.definition) or "",
            domain_number=_one(g, s, U.domainNumber),
            parents=sorted(_short(o) for o in g.objects(s, RDFS.subClassOf) if isinstance(o, URIRef))
            + sorted(_short(t) for t in types if kind == "individual" and str(t).startswith(str(U))),
            deprecated=(g.value(s, OWL.deprecated) == Literal(True)),
            successor=_short(g.value(s, U.successor)) if g.value(s, U.successor) is not None else None,
            examples=sorted(str(o) for o in g.objects(s, SKOS.example)), registry=registry,
        )
    return tuple(terms.values())


def terms(root: Path | None = None) -> list[Term]:
    return list(_terms(str(root or ontology_dir())))


def search_terms(query: str = "", kind: str | None = None, include_deprecated: bool = True,
                 root: Path | None = None) -> list[Term]:
    q = query.lower().strip()
    out = []
    for term in terms(root):
        if kind and term.kind != kind:
            continue
        if term.deprecated and not include_deprecated:
            continue
        if q and q not in term.name.lower() and q not in term.label.lower() and q not in term.definition.lower():
            continue
        out.append(term)
    return out


def relation_registry(root: Path | None = None) -> list[Term]:
    return [t for t in terms(root) if t.kind == "relation"]


def modules(root: Path | None = None) -> list[dict]:
    """Vocabulary index over the 30 domains with honest depth and competency question."""
    g = load_vocabulary(root)
    out = []
    for onto in g.subjects(RDF.type, OWL.Ontology):
        raw_number = g.value(onto, U.domainNumber)
        if raw_number is None:
            continue
        number = str(raw_number)
        out.append({
            "number": number, "iri": str(onto), "version_iri": _one(g, onto, OWL.versionIRI),
            "title": _one(g, onto, URIRef("http://purl.org/dc/terms/title")),
            "depth": "core" if g.value(onto, U.depth) == U.CoreDepth else "extension",
            "competency_question": _one(g, onto, U.competencyQuestion),
            "classes": sorted(t.name for t in terms(root) if t.kind == "class" and t.domain_number == number),
            "relations": sorted(t.name for t in terms(root) if t.kind in ("relation", "property") and t.domain_number == number),
        })
    return sorted(out, key=lambda m: m["number"])


def deprecations(root: Path | None = None) -> list[dict]:
    return [{"term": t.name, "successor": t.successor} for t in terms(root) if t.deprecated]


def migrate_deprecated(graph: Graph, root: Path | None = None) -> tuple[Graph, int]:
    """Rewrite deprecated predicates/classes to their successors. Returns (new graph, rewrites)."""
    mapping: dict[Node, Node] = {U[d["term"]]: U[d["successor"]] for d in deprecations(root) if d["successor"]}
    out = bind_all(Graph())
    count = 0
    for s, p, o in graph:
        p2, o2 = mapping.get(p, p), mapping.get(o, o) if isinstance(o, URIRef) else o
        count += (p2 != p) + (o2 != o)
        out.add((s, p2, o2))
    return out, count
