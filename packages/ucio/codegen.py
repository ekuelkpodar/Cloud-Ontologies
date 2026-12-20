"""Generate derived representations from the authoritative Turtle.

Owned by Turtle (never edit the outputs by hand; CI runs `ucio codegen --check`):
  ontology/contexts/ucio.context.jsonld   JSON-LD 1.1 context
  packages/contracts/registry.json        terms, relation registry, module index
  packages/contracts/ucio-terms.ts        TypeScript unions for the web client
  docs/ontology/vocabulary.md             vocabulary dictionary
"""

from __future__ import annotations

import json
from pathlib import Path

from rdflib.namespace import OWL, RDF, RDFS, XSD

from . import ONTOLOGY_VERSION
from .ns import BASE, PROVIDER, U
from .paths import ontology_dir, repo_root
from .vocab import deprecations, load_vocabulary, modules, relation_registry, terms


def build_context() -> dict:
    g = load_vocabulary()
    ctx: dict = {"@version": 1.1, "u": str(U), "up": str(PROVIDER), "ex": BASE + "demo/",
                 "prov": "http://www.w3.org/ns/prov#", "xsd": str(XSD), "id": "@id", "type": "@type"}
    for term in sorted(terms(), key=lambda t: t.name):
        if not term.iri.startswith(str(U)):
            continue
        subject = U[term.name]
        types = set(g.objects(subject, RDF.type))
        if OWL.ObjectProperty in types:
            ctx[term.name] = {"@id": f"u:{term.name}", "@type": "@id"}
        elif OWL.DatatypeProperty in types:
            rng = g.value(subject, RDFS.range)
            entry: dict = {"@id": f"u:{term.name}"}
            if rng is not None and str(rng).startswith(str(XSD)):
                entry["@type"] = "xsd:" + str(rng)[len(str(XSD)):]
            ctx[term.name] = entry
        elif OWL.AnnotationProperty in types:
            continue
        else:
            ctx[term.name] = f"u:{term.name}"
    ctx["wasDerivedFrom"] = {"@id": "prov:wasDerivedFrom", "@type": "@id"}
    return {"@context": ctx}


def build_registry() -> dict:
    return {
        "ontology_version": ONTOLOGY_VERSION, "namespace": str(U),
        "modules": modules(),
        "relations": [t.as_dict() for t in relation_registry()],
        "terms": [t.as_dict() for t in terms()],
        "deprecations": deprecations(),
    }


def build_typescript() -> str:
    all_terms = [t for t in terms() if t.iri.startswith(str(U))]
    classes = sorted(t.name for t in all_terms if t.kind == "class")
    relations = sorted(t.name for t in all_terms if t.kind == "relation")

    def union(name, values):
        body = "\n".join(f'  | "{v}"' for v in values)
        return f"export type {name} =\n{body};\n"

    evidence = ["observed", "declared", "inferred", "simulated", "predicted"]
    return (
        "// GENERATED from ontology/*.ttl by `ucio codegen`. Do not edit.\n"
        f'export const UCIO_VERSION = "{ONTOLOGY_VERSION}";\n'
        f'export const UCIO_NS = "{U}";\n\n'
        + union("UcioClass", classes) + "\n" + union("UcioRelation", relations) + "\n"
        + union("EvidenceKind", evidence) + "\n"
        + union("DependencyStrength", ["hard", "soft", "optional", "unknown"]) + "\n"
        + union("GroupMode", ["ALL", "ANY", "K_OF_N"])
    )


def build_vocabulary_md() -> str:
    by_domain: dict[str, list] = {}
    for t in terms():
        by_domain.setdefault(t.domain_number or "00", []).append(t)
    lines = [f"# UCIO vocabulary dictionary (release {ONTOLOGY_VERSION})", "",
             "Generated from the authoritative Turtle in `ontology/` by `ucio codegen`. Do not edit by hand.", "",
             "Depth is stated honestly: **core** modules have SHACL shapes, fixtures and executed competency",
             "queries; **extension** modules have vocabulary, one example and one competency question only.", "",
             "## Domain index", "", "| # | Domain | Depth | Classes | Competency question |", "|---|---|---|---|---|"]
    for m in modules():
        title = (m["title"] or "").split("—")[-1].strip()
        lines.append(f"| {m['number']} | {title} | {m['depth']} | {', '.join(m['classes'])} | {m['competency_question']} |")
    lines += ["", "## Relationship registry", "",
              "Direction is subject → object. No relation is transitive; indirect paths are scoped query results.", "",
              "| Predicate | Source → target | Meaning | Evidence rule | Temporal scope | Projection | Inference |",
              "|---|---|---|---|---|---|---|"]
    for r in relation_registry():
        reg = r.registry
        lines.append(f"| `u:{r.name}` | {reg.get('expected_source', '?')} → {reg.get('expected_target', '?')} | {r.definition} | "
                     f"{reg.get('evidence_rule', '—')} | {reg.get('temporal_scope', '—')} | `{reg.get('projection_name', '—')}` | {reg.get('inference_behavior', '—')} |")
    lines += ["", "## Deprecated terms", "", "| Term | Successor |", "|---|---|"]
    lines += [f"| `u:{d['term']}` | `u:{d['successor']}` |" for d in deprecations()]
    lines += ["", "## Terms by domain", ""]
    for number in sorted(by_domain):
        lines += [f"### {'Core' if number == '00' else 'Domain ' + number}", "", "| Term | Kind | Parents | Definition |", "|---|---|---|---|"]
        for t in sorted(by_domain[number], key=lambda t: (t.kind, t.name)):
            name = f"`u:{t.name}`" if t.iri.startswith(str(U)) else f"`up:{t.name}`"
            lines.append(f"| {name}{' (deprecated)' if t.deprecated else ''} | {t.kind} | {', '.join(t.parents)} | {t.definition or t.label} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def outputs() -> dict[Path, str]:
    root = repo_root()
    return {
        ontology_dir() / "contexts" / "ucio.context.jsonld": json.dumps(build_context(), indent=2, sort_keys=True) + "\n",
        root / "packages" / "contracts" / "registry.json": json.dumps(build_registry(), indent=1, sort_keys=True) + "\n",
        root / "packages" / "contracts" / "ucio-terms.ts": build_typescript(),
        root / "docs" / "ontology" / "vocabulary.md": build_vocabulary_md(),
    }


def run(check: bool = False) -> list[str]:
    """Write outputs, or with check=True return the paths that are out of date."""
    stale = []
    for path, content in outputs().items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current != content:
            stale.append(str(path))
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
    return stale
