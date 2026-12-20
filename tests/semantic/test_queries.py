"""Executable competency queries on the standalone example, RDF round trips and JSON-LD safety."""

import json

import pytest
from rdflib import Graph
from rdflib.compare import isomorphic, to_isomorphic

from ucio.jsonld import CONTEXT_IRI, RemoteContextRefused
from ucio.ns import DEMO as EX
from ucio.ns import PROVIDER, U
from ucio.paths import ontology_dir
from ucio.query import list_queries, packaged_query, select
from ucio.validation import load_data, parse_text
from ucio.vocab import load_vocabulary

EXAMPLE = ontology_dir() / "examples" / "freight-booking.ttl"


@pytest.fixture(scope="module")
def graph():
    g = Graph()
    for triple in load_vocabulary():
        g.add(triple)
    for triple in load_data(EXAMPLE):
        g.add(triple)
    return g


def test_first_query_bookings_declared_database_dependency(graph):
    rows = select(graph, packaged_query("booking-declared-database-dependency"))
    assert len(rows) == 1
    row = rows[0]
    assert row["assertion"] == str(EX.claim42) and row["database"] == str(EX.orders)
    assert row["strength"] == str(U.Hard) and row["evidence"] == str(EX.review7)
    assert row["condition"] == "accept-booking"
    # the trace-only analytics call and the cache are not declared database dependencies
    assert str(EX.analytics) not in json.dumps(rows, default=str) and str(EX["rate-cache"]) not in json.dumps(rows, default=str)


def test_cq01_vms_are_scoped_to_one_tenant_and_exclude_offerings(graph):
    a = select(graph, packaged_query("cq01-tenant-virtual-machines"), {"tenant": EX.tenantA})
    b = select(graph, packaged_query("cq01-tenant-virtual-machines"), {"tenant": EX.tenantB})
    assert [r["vm"] for r in a] == [str(EX["vm-a"])] and [r["vm"] for r in b] == [str(EX["vm-b"])]
    assert a[0]["resourceId"] != b[0]["resourceId"]  # same name and native id, different tenants
    assert str(PROVIDER["aws-ec2"]) not in json.dumps(a + b)


def test_cq03_observed_calls_are_separate_from_declared_requirements(graph):
    rows = select(graph, packaged_query("cq03-database-usage"),
                  {"tenant": EX.tenantA, "databaseName": __import__("rdflib").Literal("orders")})
    assert {(r["basis"], r["assertion"]) for r in rows} == {
        ("declared-requirement", str(EX.claim42)), ("observed-call", str(EX.call10))}
    observed = next(r for r in rows if r["basis"] == "observed-call")
    assert observed["validTo"] is not None and observed["strength"] is None


def test_cq05_cache_is_soft_with_fallback_and_capacity_condition(graph):
    from rdflib import Literal
    rows = select(graph, packaged_query("cq05-soft-dependency-fallback"),
                  {"tenant": EX.tenantA, "consumerName": Literal("booking-api")})
    assert len(rows) == 1 and rows[0]["provider"] == str(EX["rate-cache"]) and rows[0]["fallback"] == str(EX.orders)
    assert "cache hit rate 0" in rows[0]["capacityCondition"]


def test_cq04_missing_owner_is_unknown_unless_coverage_is_declared_complete(graph):
    rows = {r["service"]: r["status"] for r in select(graph, packaged_query("cq04-owner-evidence"), {"tenant": EX.tenantA})}
    assert rows[str(EX.analytics)] == "unknown-coverage-incomplete" and str(EX.booking) not in rows
    closed = Graph()
    for triple in graph:
        closed.add(triple)
    closed += parse_text("""@prefix u: <https://example.org/ucio/core/> . @prefix ex: <https://example.org/ucio/demo/> .
        ex:cov1 a u:CoverageDeclaration ; u:tenant ex:tenantA ; u:coversPredicate u:ownedBy ; u:coverageComplete true .
        ex:rate-reader u:ownedBy u:ExplicitlyUnassigned .""")
    rows = {r["service"]: r["status"] for r in select(closed, packaged_query("cq04-owner-evidence"), {"tenant": EX.tenantA})}
    assert rows[str(EX.analytics)] == "no-record-coverage-complete"
    assert rows[str(EX["rate-reader"])] == "explicitly-unassigned"


def test_cq10_comparable_products_carry_incompatible_assumptions(graph):
    rows = select(graph, packaged_query("cq10-comparable-products"), {"product": PROVIDER["aws-rds"]})
    others = {r["other"] for r in rows}
    assert others == {str(PROVIDER["azure-sql"]), str(PROVIDER["gcp-cloud-sql"]), str(PROVIDER["oci-base-database"])}
    assert all(r["assumption"] and r["otherAssumption"] for r in rows)


def test_all_packaged_queries_parse_and_run(graph):
    for name in list_queries():
        select(graph, packaged_query(name))


def test_updates_and_federation_are_refused(graph):
    for bad in ("DELETE WHERE { ?s ?p ?o }", "SELECT * WHERE { SERVICE <http://x/> { ?s ?p ?o } }"):
        with pytest.raises(ValueError):
            select(graph, bad)


def test_rdf_round_trip_is_semantically_equivalent():
    original = load_data(EXAMPLE)
    for fmt in ("turtle", "nt", "json-ld"):
        again = Graph()
        again.parse(data=original.serialize(format=fmt), format=fmt)
        assert isomorphic(original, again), fmt  # compared by graph isomorphism, not serialization order


def test_jsonld_with_packaged_context_matches_turtle_and_remote_context_is_refused():
    doc = {"@context": CONTEXT_IRI, "id": "ex:claim42", "type": "DependencyAssertion",
           "consumer": "ex:booking", "provider": "ex:orders", "strength": "u:Hard",
           "validFrom": "2026-01-01T00:00:00Z", "wasDerivedFrom": "ex:review7"}
    from_jsonld = parse_text(json.dumps(doc), "json-ld")
    from_turtle = parse_text("""@prefix u: <https://example.org/ucio/core/> . @prefix ex: <https://example.org/ucio/demo/> .
        @prefix xsd: <http://www.w3.org/2001/XMLSchema#> . @prefix prov: <http://www.w3.org/ns/prov#> .
        ex:claim42 a u:DependencyAssertion ; u:consumer ex:booking ; u:provider ex:orders ; u:strength u:Hard ;
            u:validFrom "2026-01-01T00:00:00Z"^^xsd:dateTime ; prov:wasDerivedFrom ex:review7 .""")
    assert to_isomorphic(from_jsonld) == to_isomorphic(from_turtle)
    with pytest.raises(RemoteContextRefused):
        parse_text(json.dumps({"@context": "https://attacker.invalid/ctx.jsonld", "id": "ex:x"}), "json-ld")
