"""M1 gate: every module parses; the 30-domain index is complete and honest; release metadata is sane."""

import json
from pathlib import Path

import pytest
from rdflib import Graph
from rdflib.namespace import OWL, RDF, RDFS, SKOS

from ucio import codegen
from ucio.ns import U
from ucio.paths import ontology_dir
from ucio.vocab import deprecations, load_vocabulary, migrate_deprecated, modules, relation_registry, terms

TTL_FILES = sorted(ontology_dir().rglob("*.ttl"))


@pytest.mark.parametrize("path", TTL_FILES, ids=lambda p: str(p.relative_to(ontology_dir())))
def test_every_turtle_file_parses(path: Path):
    graph = Graph()
    graph.parse(path, format="turtle")
    assert len(graph) > 0


def test_thirty_domains_each_with_class_relation_example_and_question():
    index = modules()
    assert [m["number"] for m in index] == [f"{i:02d}" for i in range(1, 31)]
    for module in index:
        assert module["classes"], module["number"]
        assert module["relations"], f"domain {module['number']} has no relationship"
        assert module["competency_question"] and "?" in module["competency_question"]
        assert module["depth"] in {"core", "extension"}
        assert module["version_iri"].startswith("https://example.org/ucio/release/0.2.0/")
        slug = module["iri"].rsplit("/", 1)[-1]
        example = ontology_dir() / "examples" / f"{module['number']}-{slug}.ttl"
        assert example.exists() and len(Graph().parse(example, format="turtle")) >= 1
    assert sum(m["depth"] == "core" for m in index) == 20 and sum(m["depth"] == "extension" for m in index) == 10


MINIMUM_CONCEPTS = {
    "01": "CloudProvider ProviderService Offering SKU", "02": "Region Zone FaultDomain Jurisdiction",
    "03": "DataCenter Host Rack PowerDomain CoolingSystem", "04": "ComputeResource VirtualMachine InstanceType Accelerator",
    "05": "Bucket Volume FileShare Snapshot StorageClass", "06": "VirtualNetwork Subnet Interface Route LoadBalancer DNSService",
    "07": "Hypervisor VirtualHost PlacementGroup", "08": "Cluster Namespace Deployment ReplicaSet Pod Container Service",
    "09": "Function Trigger Revision Invocation", "10": "DatabaseService DatabaseInstance Replica ConnectionPool",
    "11": "Principal WorkloadIdentity Role Binding Permission", "12": "Control Finding Assessment Remediation Evidence",
    "13": "Dataset Classification LineageActivity Steward", "14": "MetricSeries Observation Trace Alert MeasurementWindow",
    "15": "SLI SLO ErrorBudget RedundancyGroup FailureDomain", "16": "Backup RestoreTest RecoveryPlan RTO RPO",
    "17": "Charge Allocation Price Currency UsageQuantity", "18": "Requirement Framework Obligation Applicability Exception",
    "19": "Application Microservice Endpoint BusinessService", "20": "Repository Build Artifact Release ChangeSet",
    "21": "Model ModelVersion InferenceEndpoint GPUAllocation", "22": "Pipeline Job Warehouse DataLake",
    "23": "Broker Queue Topic Producer Consumer", "24": "EdgeNode Gateway DeviceFleet",
    "25": "Incident SLA Runbook ServiceCatalogEntry", "26": "Quota Reservation CapacityPool ScalingPolicy",
    "27": "Tenant Organization Account Subscription Project Team", "28": "EnergyReading EmissionFactor EstimateBoundary",
    "29": "DependencyAssertion DependencyGroup AlternatePath",
    "30": "Agent Intent Proposal PolicyDecision Approval Execution Verification",
}


@pytest.mark.parametrize("number,names", sorted(MINIMUM_CONCEPTS.items()))
def test_minimum_concepts_of_the_brief_exist(number, names):
    by_name = {t.name: t for t in terms() if t.kind == "class"}
    for name in names.split():
        assert name in by_name, f"missing class u:{name}"
        assert by_name[name].domain_number == number, f"u:{name} should belong to domain {number}"


def test_every_class_and_relation_has_label_and_definition():
    g = load_vocabulary()
    missing = []
    for cls in g.subjects(RDF.type, OWL.Class):
        if str(cls).startswith(str(U)) and (g.value(cls, RDFS.label) is None or g.value(cls, SKOS.definition) is None):
            missing.append(str(cls))
    assert not missing, missing
    for relation in relation_registry():
        assert relation.definition, relation.name
        assert relation.registry.get("projection_name"), relation.name
        assert relation.registry.get("expected_source") and relation.registry.get("expected_target"), relation.name


def test_registry_covers_the_brief_predicates_and_none_is_transitive():
    names = {r.name for r in relation_registry()}
    required = ("partOf locatedIn hostedOn deployedFrom calls dependsOn publishesTo consumesFrom replicatesTo failsOverTo "
                "ownedBy managedBy protectedBy governedBy supports measuredBy attributedTo derivedFrom proposes authorizes verifies").split()
    assert not [n for n in required if n not in names]
    g = load_vocabulary()
    assert list(g.subjects(RDF.type, OWL.TransitiveProperty)) == []
    assert list(g.subject_objects(OWL.sameAs)) == []  # reserved for verified identical individuals
    core = {r.name: r for r in relation_registry()}
    for name, relation in core.items():        # every registered relation, not only the brief's table
        for key in ("expected_source", "expected_target", "projection_name", "evidence_rule", "temporal_scope", "inference_behavior"):
            assert relation.registry.get(key), f"{name} lacks {key}"
        assert relation.examples, f"{name} has no example"
        for example in relation.examples:      # an example uses the relation it illustrates and parses as a statement
            example_graph = Graph().parse(format="turtle", data=f"@prefix u: <{U}> . @prefix ex: <https://example.org/x/> . {example}")
            assert any(str(pred) == relation.iri for _, pred, _ in example_graph), f"{name}: example does not use the relation"


def test_release_metadata_and_stable_term_iris():
    g = load_vocabulary()
    ontologies = list(g.subjects(RDF.type, OWL.Ontology))
    assert len(ontologies) >= 33
    for onto in ontologies:
        version = g.value(onto, OWL.versionIRI)
        assert version is not None and "/release/0.2.0/" in str(version), onto
        assert str(g.value(onto, OWL.priorVersion)) == str(version).replace("/release/0.2.0/", "/release/0.1.0/"), onto
    # Term IRIs carry no version segment.
    assert all("/release/" not in t.iri for t in terms())


def test_deprecations_are_machine_readable_and_migratable():
    assert {"term": "requires", "successor": "dependsOn"} in deprecations()
    old = Graph()
    old.add((U.a, U.requires, U.b))
    migrated, rewrites = migrate_deprecated(old)
    assert rewrites == 1 and (U.a, U.dependsOn, U.b) in migrated and (U.a, U.requires, U.b) not in migrated


def test_generated_representations_are_in_sync_with_turtle():
    """Schema-drift check: JSON-LD context, registry JSON, TS types and docs derive from Turtle."""
    assert codegen.run(check=True) == []


def test_context_owns_no_term_that_turtle_does_not_define():
    context = json.loads((ontology_dir() / "contexts" / "ucio.context.jsonld").read_text())["@context"]
    defined = {t.name for t in terms()}
    reserved = {"@version", "u", "up", "ex", "prov", "xsd", "id", "type", "wasDerivedFrom"}
    assert set(context) - reserved <= defined


def test_constraints_query_examples_and_changes_come_from_the_ontology_files():
    from rdflib.namespace import RDF, SH

    from ucio.paths import ontology_dir
    from ucio.vocab import changelog, constraints, load_shapes, query_examples, terms

    shapes, by_class = load_shapes(), constraints()
    names = {t.name for t in terms()}
    assert set(by_class) <= names                                           # every shape targets a term that exists
    declared = sum(1 for shape in shapes.subjects(RDF.type, SH.NodeShape) for _ in shapes.objects(shape, SH.targetClass)
                   for _ in shapes.objects(shape, SH.property))
    assert sum(len(v) for v in by_class.values()) == declared > 20           # none dropped, none invented
    tenant = next(r for r in by_class["Assertion"] if r["path"] == "tenant")
    assert (tenant["min_count"], tenant["max_count"], tenant["node_kind"]) == (1, 1, "IRI") and "exactly one tenant" in tenant["message"]
    kind = next(r for r in by_class["Assertion"] if r["path"] == "evidenceKind")
    assert kind["one_of"] == ["Declared", "Inferred", "Observed", "Predicted", "Simulated"]
    confidence = next(r for r in by_class["Assertion"] if r["path"] == "confidence")
    assert (confidence["min_inclusive"], confidence["max_inclusive"]) == (0, 1)
    assert all(r["path"] in names for rows in by_class.values() for r in rows if r["path"] and ":" not in r["path"] and "/" not in r["path"])

    queries = query_examples()
    assert {q["file"] for q in queries} == {p.name for p in (ontology_dir() / "queries").glob("*.rq")} and len(queries) >= 10
    for q in queries:
        assert q["description"] and q["terms"] and set(q["terms"]) <= names, q["file"]   # a query never uses an undefined term

    releases = changelog()
    assert [(r["version"], r["date"]) for r in releases] == [("0.2.0", "2026-12-29"), ("0.1.0", "2026-12-20")]      # newest first
    assert any("u:requires" in e and "u:dependsOn" in e for e in releases[1]["entries"])
    assert any("u:FailureScenario" in e for e in releases[0]["entries"]) and not any("eprecated" in e for e in releases[0]["entries"])
