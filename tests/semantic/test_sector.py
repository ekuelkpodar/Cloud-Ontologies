"""The sector package: one class and three links on top of the core, validated without any provider logic."""

import json

from rdflib import Graph

from aci.integrations import sector
from tests.conftest import ROOT
from ucio.validation import validate_two_phase
from ucio.vocab import load_shapes, load_vocabulary, terms


def _graphs():
    vocabulary, shapes, example = sector.load(ROOT)
    return vocabulary, load_vocabulary() + vocabulary, load_shapes() + shapes, example


def test_the_synthetic_freight_example_links_all_five_things_and_conforms():
    _, vocabulary, shapes, example = _graphs()
    report, _ = validate_two_phase(example, shapes=shapes, vocabulary=vocabulary)
    assert report.conforms, [v.message for v in report.violations]
    found = {row[0].toPython(): [str(x) for x in row[1:]] for row in example.query("""
        PREFIX u: <https://example.org/ucio/core/> PREFIX us: <https://example.org/ucio/sector/>
        SELECT ?status ?org ?service ?sector ?requirement ?evidence WHERE {
          ?org a u:Organization ; us:operatesIn ?sector . ?service us:servesSector ?sector ; u:ownedBy ?org .
          ?requirement us:appliesToSector ?sector . ?a u:assesses ?service ; u:mapsToRequirement ?requirement ;
             u:supportedByEvidence ?evidence ; u:reviewStatus ?status . }""")}
    assert list(found) == ["awaiting-review"] and len(found["awaiting-review"]) == 5      # one chain, not yet accepted


def test_sector_shapes_refuse_unowned_services_uncited_requirements_and_unevidenced_assessments():
    sector_vocabulary, vocabulary, shapes, _ = _graphs()
    bad = Graph()
    bad.parse(format="turtle", data="""@prefix u: <https://example.org/ucio/core/> . @prefix us: <https://example.org/ucio/sector/> .
        @prefix ex: <https://example.org/x/> .
        ex:s a u:BusinessService ; us:servesSector us:freight-logistics . ex:r a u:Requirement ; us:appliesToSector us:freight-logistics .
        ex:a a u:Assessment ; u:mapsToRequirement ex:r .""")
    report, _ = validate_two_phase(bad + sector_vocabulary, shapes=shapes, vocabulary=vocabulary)
    messages = " ".join(sorted({v.message for v in report.violations}))
    assert not report.conforms
    for expected in ("must name the organization or team that owns it", "must cite where it comes from", "must reference its evidence",
                     "exactly one review status"):
        assert expected in messages


def test_package_manifest_is_current_and_carries_no_provider_logic():
    manifest = sector.package(ROOT)
    assert json.loads((ROOT / "packages/contracts/sector-package.json").read_text()) == manifest       # `make docs` keeps it current
    assert manifest["version"] == "ucio-sector-0.1.0" and manifest["provider_logic"]["provider_namespaces_referenced"] == []
    core = {t.iri for t in terms()}
    assert set(manifest["identifiers"]["core_terms_used"]) <= core                                     # it only uses terms that exist
    assert len(manifest["identifiers"]["defined_here"]) == 4 and all(i.startswith(sector.SECTOR_NS) for i in manifest["identifiers"]["defined_here"])
    for entry in manifest["files"] + manifest["event_contracts"]:
        assert (ROOT / entry["path"]).is_file() and entry["sha256"] == sector._sha(ROOT / entry["path"])
    for text in ((ROOT / name).read_text() for name in sector.FILES):
        assert "ucio/provider" not in text and "aws" not in text.lower() and "azure" not in text.lower()
