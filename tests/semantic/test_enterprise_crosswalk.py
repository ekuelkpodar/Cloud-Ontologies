"""The enterprise crosswalk names only terms that exist, and proposes only terms that do not."""
import re

from rdflib import Graph
from rdflib.namespace import OWL, RDF

from tests.conftest import ROOT
from ucio.ns import U
from ucio.paths import ontology_dir

DOC = (ROOT / "docs/enterprise/ontology-crosswalk.md").read_text()


def classes() -> set[str]:
    graph = Graph()
    for path in [*sorted((ontology_dir() / "core").glob("*.ttl")), *sorted((ontology_dir() / "modules").glob("*.ttl"))]:
        graph.parse(path)
    return {str(s).removeprefix(str(U)) for s in graph.subjects(RDF.type, OWL.Class) if str(s).startswith(str(U))}


def test_mapped_terms_exist_and_proposed_terms_do_not():
    existing, proposed = DOC.split("## Objects with no term yet")
    proposed = proposed.split("## Open work")[0]
    defined = classes()
    mapped = set(re.findall(r"`u:([A-Za-z]+)`", existing.split("## Objects that correspond to an existing term")[1]))
    assert len(mapped) >= 18 and mapped <= defined, sorted(mapped - defined)
    new = {row.split("|")[2].strip().strip("`").removeprefix("u:") for row in proposed.splitlines() if row.startswith("| ") and "`u:" in row.split("|")[2]}
    assert len(new) == 6 and not new & defined, sorted(new & defined)       # once a term is minted, this page has to move it to the first table
    assert "added **no ontology\nterm**" in DOC or "added **no ontology term**" in DOC
