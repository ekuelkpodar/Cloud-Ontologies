"""SHACL validation with machine-readable reports (brief §5.5).

Order matters: `validate_two_phase` validates asserted data first (no inference),
so inferable types can never mask invalid input; then entails; then validates the
asserted + inferred graph and checks disjointness.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from pyshacl import validate as _shacl_validate
from rdflib import Graph
from rdflib.namespace import RDF, SH

from .ns import SHAPE, bind_all
from .reasoning import RULESET_VERSION, Entailment, entail
from .vocab import load_shapes, load_vocabulary

MAX_TRIPLES = 200_000


@dataclass
class Violation:
    focus_node: str
    path: str | None
    severity: str
    message: str
    shape: str | None
    constraint: str | None
    value: str | None
    suggested_repair: str | None
    phase: str

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class ValidationReport:
    conforms: bool
    violations: list[Violation] = field(default_factory=list)
    inconsistencies: list[dict] = field(default_factory=list)
    phases: list[str] = field(default_factory=list)
    ruleset: str = RULESET_VERSION
    triples_checked: int = 0

    def as_dict(self) -> dict:
        return {"conforms": self.conforms, "phases": self.phases, "ruleset": self.ruleset,
                "triples_checked": self.triples_checked,
                "violations": [v.as_dict() for v in self.violations], "inconsistencies": self.inconsistencies}


def _collect(results: Graph, shapes: Graph, phase: str) -> list[Violation]:
    out = []
    for result in results.subjects(RDF.type, SH.ValidationResult):
        source = results.value(result, SH.sourceShape)
        repair = shapes.value(source, SHAPE.repair) if source is not None else None
        if repair is None:
            constraint = results.value(result, SH.sourceConstraint)
            if constraint is not None:
                repair = shapes.value(constraint, SHAPE.repair)
        severity = results.value(result, SH.resultSeverity)
        path = results.value(result, SH.resultPath)
        value = results.value(result, SH.value)
        component = results.value(result, SH.sourceConstraintComponent)
        messages = sorted(str(m) for m in results.objects(result, SH.resultMessage))
        out.append(Violation(
            focus_node=str(results.value(result, SH.focusNode)), path=str(path) if path is not None else None,
            severity=str(severity).rsplit("#", 1)[-1] if severity is not None else "Violation",
            message=messages[0] if messages else "", shape=str(source) if source is not None else None,
            constraint=str(component).rsplit("#", 1)[-1] if component is not None else None,
            value=str(value) if value is not None else None,
            suggested_repair=str(repair) if repair is not None else None, phase=phase))
    return sorted(out, key=lambda v: (v.focus_node, v.path or "", v.message))


def validate_graph(data: Graph, *, shapes: Graph | None = None, vocabulary: Graph | None = None,
                   phase: str = "asserted") -> ValidationReport:
    """Single SHACL pass with no inference."""
    if len(data) > MAX_TRIPLES:
        raise ValueError(f"payload exceeds the bounded validation size of {MAX_TRIPLES} triples")
    shapes = shapes or load_shapes()
    vocabulary = vocabulary or load_vocabulary()
    # The vocabulary (class hierarchy, code lists, provider individuals) is merged in explicitly so
    # that sh:class and subclass targets resolve; no entailment is applied at this point.
    merged = bind_all(Graph())
    for triple in vocabulary:
        merged.add(triple)
    for triple in data:
        merged.add(triple)
    conforms, results, _ = _shacl_validate(
        merged, shacl_graph=shapes, inference="none", abort_on_first=False,
        allow_infos=True, allow_warnings=True, meta_shacl=False, advanced=True, js=False, do_owl_imports=False)
    violations = _collect(results, shapes, phase)
    blocking = [v for v in violations if v.severity == "Violation"]
    return ValidationReport(conforms=not blocking, violations=violations, phases=[phase], triples_checked=len(data))


def validate_two_phase(data: Graph, *, shapes: Graph | None = None,
                       vocabulary: Graph | None = None) -> tuple[ValidationReport, Entailment | None]:
    """Validate → infer → validate again. Inference only runs when the asserted data is valid."""
    vocabulary = vocabulary or load_vocabulary()
    first = validate_graph(data, shapes=shapes, vocabulary=vocabulary, phase="asserted")
    if not first.conforms:
        return first, None
    entailment = entail(data, vocabulary)
    merged = bind_all(Graph())
    for triple in data:
        merged.add(triple)
    for triple in entailment.inferred:
        merged.add(triple)
    second = validate_graph(merged, shapes=shapes, vocabulary=vocabulary, phase="asserted+inferred")
    report = ValidationReport(
        conforms=second.conforms and not entailment.inconsistencies,
        violations=first.violations + second.violations, inconsistencies=entailment.inconsistencies,
        phases=["asserted", "inference", "asserted+inferred"], triples_checked=len(merged))
    return report, entailment


def load_data(source: str | Path, fmt: str | None = None) -> Graph:
    """Parse a LOCAL Turtle/JSON-LD file. Remote documents and remote JSON-LD contexts are refused."""
    text = str(source)
    if "://" in text:
        raise ValueError("remote documents are not dereferenced")
    path = Path(text)
    fmt = fmt or {"ttl": "turtle", "jsonld": "json-ld", "json": "json-ld", "nt": "nt"}.get(path.suffix.lstrip("."), "turtle")
    return parse_text(path.read_text(encoding="utf-8"), fmt)


def parse_text(text: str, fmt: str = "turtle") -> Graph:
    graph = bind_all(Graph())
    if fmt == "json-ld":
        import json

        from .jsonld import inline_local_context
        text = json.dumps(inline_local_context(json.loads(text)))
    graph.parse(data=text, format=fmt)
    return graph
