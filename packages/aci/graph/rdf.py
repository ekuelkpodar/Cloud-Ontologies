"""RDF projection of a point-in-time view (rebuildable; the assertion store stays authoritative).

Each claim becomes a reified u:Assertion with tenant, both time axes, evidence kind, origin and
provenance, plus the direct triple for convenient querying. Instance IRIs are opaque.
The slice is validated with the same shapes as hand-written data (validate → infer → validate).
"""

from __future__ import annotations

from rdflib import RDF, Graph, Literal, Namespace
from rdflib.namespace import XSD

from ucio.identity import tenant_key
from ucio.ns import bind_all

from .view import UNASSIGNED_NATIVE_ID, GraphView

U = Namespace("https://example.org/ucio/core/")
UP = Namespace("https://example.org/ucio/provider/")
ID = Namespace("https://example.org/ucio/id/")
PROV = Namespace("http://www.w3.org/ns/prov#")
CLOUD_PROVIDERS = {"aws", "azure", "gcp", "oci", "kubernetes", "private"}
EVIDENCE = {"observed": U.Observed, "declared": U.Declared, "inferred": U.Inferred, "simulated": U.Simulated, "predicted": U.Predicted}
STRENGTH = {"hard": U.Hard, "soft": U.Soft, "optional": U.Optional, "unknown": U.UnknownStrength}
MODE = {"ANY": U.Any, "ALL": U.All, "K_OF_N": U.KOfN}
DATA_PROPS = {"capacity_units": U.capacityUnits, "reserved_units": U.reservedUnits, "pool_size": U.poolSize,
              "billed_cost": U.billedCost, "billing_currency": U.billingCurrency, "outcome": U.outcome,
              "review_status": U.reviewStatus, "unit": U.unit, "numeric_value": U.numericValue}


def _dt(value: str) -> Literal:
    return Literal(value, datatype=XSD.dateTime)


def to_rdf(view: GraphView) -> Graph:
    g = Graph()
    bind_all(g)
    g.bind("id", ID)
    tenant = ID[tenant_key(view.tenant_id)]
    g.add((tenant, RDF.type, U.Tenant))
    for node in view.nodes.values():
        s = ID[node.id]
        g.add((s, RDF.type, U[node.cls]))
        g.add((s, U.tenant, tenant))
        g.add((s, U.resourceId, Literal(node.id)))
        g.add((s, U.nativeKind, Literal(node.native_kind)))
        if node.provider in CLOUD_PROVIDERS:
            g.add((s, U.cloudProvider, UP[node.provider]))
        if node.present:
            g.add((s, U.displayName, Literal(node.label)))
        if node.attrs.get("offering"):
            g.add((s, U.instanceOfOffering, UP[node.attrs["offering"]]))
        if node.cls == "RestoreTest" and node.sources:      # a dated record: when the test was carried out
            g.add((s, U.validFrom, _dt(min(src["valid_from"] for src in node.sources))))
        for key, prop in DATA_PROPS.items():
            if node.attrs.get(key) is not None:
                g.add((s, prop, Literal(node.attrs[key])))
        if node.cls in ("DependencyGroup", "RedundancyGroup"):
            g.add((s, U.groupMode, MODE.get(str(node.attrs.get("mode", "ALL")).upper(), U.All)))
            if node.attrs.get("k_required") is not None:
                g.add((s, U.kRequired, Literal(int(node.attrs["k_required"]))))
            if node.attrs.get("grace_period_seconds") is not None:
                g.add((s, U.gracePeriodSeconds, Literal(node.attrs["grace_period_seconds"])))
            if node.attrs.get("retry_budget") is not None:
                g.add((s, U.retryBudget, Literal(int(node.attrs["retry_budget"]))))
    unassigned = {row["resource_id"] for row in view.db.query(
        "SELECT resource_id FROM native_ids WHERE tenant_id = ? AND native_id = ?", (view.tenant_id, UNASSIGNED_NATIVE_ID))}
    for e in view.edges:
        s, o, a = ID[e["subject_id"]], ID[e["object_id"]], ID[e["assertion_id"]]
        if e["predicate"] == "ownedBy" and e["object_id"] in unassigned:
            o = U.ExplicitlyUnassigned      # a record that says nobody owns it, not an owner
        g.add((s, U[e["predicate"]], o))
        if e["kind"] == "link" and e["predicate"] == "member":
            continue  # group membership is structure of the group node, not a separate claim
        value = e["value"]
        if e["kind"] == "dependency":
            g.add((a, RDF.type, U.DependencyAssertion))
            g.add((a, U.consumer, s))
            g.add((a, U.provider, o))
            g.add((a, U.strength, STRENGTH.get(value.get("strength", "unknown"), U.UnknownStrength)))
            if value.get("condition"):
                g.add((a, U.condition, Literal(value["condition"])))
            if value.get("fallback_id"):
                g.add((a, U.fallback, ID[value["fallback_id"]]))
            if value.get("capacity_condition"):
                g.add((a, U.capacityCondition, Literal(value["capacity_condition"])))
        else:
            g.add((a, RDF.type, U.RelationAssertion))
            g.add((a, U.assertionSubject, s))
            g.add((a, U.assertionPredicate, U[e["predicate"]]))
            g.add((a, U.assertionObject, o))
        g.add((a, U.tenant, tenant))
        g.add((a, U.validFrom, _dt(e["valid_from"])))
        if e["valid_to"]:
            g.add((a, U.validTo, _dt(e["valid_to"])))
        g.add((a, U.recordedAt, _dt(e["recorded_from"])))
        g.add((a, U.evidenceKind, EVIDENCE[e["evidence_kind"]]))
        g.add((a, U.origin, U.Synthetic if e["origin"] == "synthetic" else U.Real))
        g.add((a, U.source, Literal(e["source"])))
        if e["confidence"] is not None:
            g.add((a, U.confidence, Literal(float(e["confidence"]))))
        if value.get("sample_coverage") is not None:
            g.add((a, U.sampleCoverage, Literal(float(value["sample_coverage"]))))
        g.add((a, PROV.wasDerivedFrom, ID[f"e_{e['event_seq']}"]))
        if e["evidence_kind"] == "inferred":
            g.add((a, U.ruleVersion, Literal(f"{value.get('rule')}/{value.get('rule_version')}")))
            for premise in value.get("premises", []):
                g.add((a, U.premise, ID[premise]))
    return g
