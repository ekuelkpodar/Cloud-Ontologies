"""RDF projection of the stored enterprise records (rebuildable; the store stays authoritative).

Projected, for one tenant and only what was recorded at or before `known_at`:
  structural findings      -> u:Finding
  posture exceptions       -> u:Exception
  incidents                -> u:Incident, and each hypothesis that rests on a record -> u:IncidentHypothesis
  calibration runs         -> u:CalibratedModel
  proposals                -> u:Proposal, with u:restsOn when a model stood behind the prediction
  registered operations    -> u:OperationType (platform-wide, no tenant)

Not projected, because nothing stores them: posture answers, failure scenarios and their evaluations,
resource plans and graph measures are computed on request and returned, not kept. A hypothesis that rests
only on a stated symptom is left out: a symptom is what the caller said, not a record.
"""

from __future__ import annotations

import json

from rdflib import RDF, RDFS, Graph, Literal
from rdflib.namespace import XSD

from ucio.identity import tenant_key
from ucio.ns import bind_all
from ucio.temporal import norm_ts

from ..governance import execution
from ..store.db import Database
from .rdf import ID, U

ORIGIN = {"generated": U.Synthetic, "measured": U.Real}


def _dt(value: str) -> Literal:
    return Literal(norm_ts(value), datatype=XSD.dateTime)


def records_to_rdf(db: Database, tenant_id: str, known_at: str) -> tuple[Graph, dict]:
    """The graph, and counts of what was projected and what was left out."""
    g = Graph()
    bind_all(g)
    g.bind("id", ID)
    tenant, known = ID[tenant_key(tenant_id)], norm_ts(known_at)
    g.add((tenant, RDF.type, U.Tenant))
    counts = {"findings": 0, "exceptions": 0, "incidents": 0, "hypotheses": 0, "hypotheses_without_a_record": 0, "models": 0, "proposals": 0,
              "proposals_resting_on_a_model": 0, "operation_types": 0}

    def own(node, cls):
        g.add((node, RDF.type, cls))
        g.add((node, U.tenant, tenant))

    findings = set()
    for row in db.query("SELECT finding_id, detector, subject, severity, state, first_seen FROM structural_findings WHERE tenant_id = ? AND first_seen <= ? ORDER BY finding_id",
                        (tenant_id, known)):
        node = ID[f"f_{row['finding_id']}"]
        own(node, U.Finding)
        g.add((node, RDFS.label, Literal(f"{row['detector']} ({row['severity']}, {row['state']})")))
        g.add((node, U.recordedAt, _dt(row["first_seen"])))
        if str(row["subject"]).startswith("r_"):
            g.add((node, U.derivedFrom, ID[row["subject"]]))
        findings.add(row["finding_id"])
        counts["findings"] += 1

    for row in db.query("SELECT exception_id, rule_id, resource_id, created_at, expires_at FROM posture_exceptions WHERE tenant_id = ? AND created_at <= ? ORDER BY exception_id",
                        (tenant_id, known)):
        node = ID[row["exception_id"]]
        own(node, U.Exception)
        g.add((node, RDFS.label, Literal(f"exception to {row['rule_id']}")))
        g.add((node, U.derivedFrom, ID[row["resource_id"]]))
        g.add((node, U.recordedAt, _dt(row["created_at"])))
        g.add((node, U.expiresAt, _dt(row["expires_at"])))
        counts["exceptions"] += 1

    for row in db.query("SELECT incident_id, service_id, created_at, outcome, document FROM incidents WHERE tenant_id = ? AND created_at <= ? ORDER BY incident_id", (tenant_id, known)):
        incident = ID[row["incident_id"]]
        own(incident, U.Incident)
        g.add((incident, RDFS.label, Literal(f"incident ({row['outcome']})")))
        g.add((incident, U.recordedAt, _dt(row["created_at"])))
        g.add((incident, U.derivedFrom, ID[row["service_id"]]))
        counts["incidents"] += 1
        hypotheses = (json.loads(row["document"]).get("correlation") or {}).get("hypotheses") or []
        for n, h in enumerate(hypotheses):
            records = [ID[f"f_{e['finding']}"] for e in h.get("evidence", []) if e.get("finding") in findings]
            records += [ID[e["resource"]] for e in h.get("evidence", []) if e.get("resource")]
            if not records:
                counts["hypotheses_without_a_record"] += 1
                continue
            node = ID[f"{row['incident_id']}-h{n}"]
            own(node, U.IncidentHypothesis)
            g.add((node, RDFS.label, Literal(str(h.get("kind")))))
            g.add((node, U.hypothesisFor, incident))
            g.add((node, U.hypothesisShare, Literal(float(h.get("share", 0.0)))))
            for record in records:
                g.add((node, U.derivedFrom, record))
            counts["hypotheses"] += 1

    models = set()
    for row in db.query("SELECT model_id, state, data_origin, created_at FROM twin_models WHERE tenant_id = ? AND created_at <= ? ORDER BY model_id", (tenant_id, known)):
        node = ID[row["model_id"]]
        own(node, U.CalibratedModel)
        g.add((node, U.calibrationState, Literal(row["state"])))
        g.add((node, U.fittedToOrigin, ORIGIN.get(row["data_origin"], U.Synthetic)))      # an origin this code does not know is never read as real
        g.add((node, U.recordedAt, _dt(row["created_at"])))
        models.add(row["model_id"])
        counts["models"] += 1

    for row in db.query("SELECT proposal_id, plan, digest, created_at FROM proposals WHERE tenant_id = ? AND created_at <= ? ORDER BY proposal_id", (tenant_id, known)):
        plan, node = json.loads(row["plan"]), ID[row["proposal_id"]]
        own(node, U.Proposal)
        g.add((node, U.operation, Literal(plan["operation"])))
        g.add((node, U.targetResource, ID[plan["target_uid"]]))
        g.add((node, U.planDigest, Literal(row["digest"])))
        g.add((node, U.expiresAt, _dt(plan["expires_at"])))
        g.add((node, U.fromReplicas, Literal(int(plan["from"]))))
        g.add((node, U.toReplicas, Literal(int(plan["to"]))))
        g.add((node, U.minimumReplicas, Literal(int(plan["bounds"]["minimum"]))))
        g.add((node, U.maximumReplicas, Literal(int(plan["bounds"]["maximum"]))))
        g.add((node, U.maximumStep, Literal(int(plan["bounds"]["maximum_step"]))))
        counts["proposals"] += 1
        first = db.one("SELECT detail FROM proposal_transitions WHERE tenant_id = ? AND proposal_id = ? ORDER BY seq LIMIT 1", (tenant_id, row["proposal_id"]))
        basis = (json.loads(first["detail"]) if first else {}).get("model_basis") or {}
        if basis.get("model_id") in models:
            g.add((node, U.restsOn, ID[basis["model_id"]]))
            counts["proposals_resting_on_a_model"] += 1

    for name, op in sorted(execution.OPERATIONS.items()):
        node = ID[f"op_{name}"]
        g.add((node, RDF.type, U.OperationType))
        g.add((node, RDFS.label, Literal(name)))
        g.add((node, U.riskClass, Literal(op["risk_class"])))
        g.add((node, U.reversible, Literal(bool(op["reversible"]))))
        counts["operation_types"] += 1
    return g, counts
