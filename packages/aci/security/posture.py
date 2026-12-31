"""Posture rules over one tenant's recorded graph (enterprise brief W11).

A rule looks at recorded facts about resources it applies to and answers one of five things:

    pass             the recorded fact satisfies the rule
    fail             the recorded fact breaks the rule
    unknown          the fact is not recorded, or its value is not one the rule recognizes
    stale            the fact is recorded, and too old to rely on
    not_applicable   the rule does not concern this resource

Missing data is never a pass. A summary of these answers is not a compliance statement and certifies nothing.
The rules read the store only: nothing is scanned, probed or tested, and a failed rule is not evidence that
something can be exploited.

Rules are not mapped to any published control catalogue here. Such a mapping needs the catalogue's current text
and licence to be checked first; a caller may supply its own mapping table, which is echoed back as the caller's.
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from ucio.temporal import norm_ts, parse_ts

from ..store.db import Database

PACK = {"id": "baseline", "version": "3", "control_mappings": "none: no published catalogue has been verified for this pack"}
STATUSES = ("pass", "fail", "unknown", "stale", "not_applicable")
SEVERITY_WEIGHT = {"high": 3.0, "medium": 2.0, "low": 1.0}
DEFAULT_STALE_AFTER_S = 24 * 3600
MAX_EXCEPTION_DAYS = 180

RULES: list[dict] = [
    {"id": "storage.public-access", "version": "1", "title": "Object storage does not allow public access", "severity": "high", "applies_to": ["Bucket"],
     "check": {"kind": "attribute", "attribute": "public_access", "pass": ["none", "blocked", "private", "false", "enforced"],
               "fail": ["blob", "container", "public", "true", "allusers", "public-read", "public-read-write"]},
     "remediation": "Review who needs the data and remove public access if nobody outside does. This is a suggestion for a person, not an action."},
    {"id": "storage.versioning", "version": "1", "title": "Object storage keeps earlier versions", "severity": "medium", "applies_to": ["Bucket"],
     "check": {"kind": "attribute", "attribute": "versioning", "pass": ["enabled", "true"], "fail": ["suspended", "disabled", "false", "off"]},
     "remediation": "Enable versioning where accidental overwrite or deletion would matter."},
    {"id": "database.multi-zone", "version": "1", "title": "Databases run in more than one zone", "severity": "medium", "applies_to": ["DatabaseInstance"],
     "check": {"kind": "attribute", "attribute": "multi_az", "pass": ["true"], "fail": ["false"]},
     "remediation": "Check whether a replica in another zone covers this instance before changing it."},
    {"id": "database.replica-elsewhere", "version": "1", "title": "A database's replicas are not all recorded in the same place as it", "severity": "medium",
     "applies_to": ["DatabaseInstance"], "check": {"kind": "replica-placement", "predicate": "replicatesTo", "placements": ["locatedIn", "inZone"]},
     "remediation": "Ask the owner whether a replica outside this region or zone is intended. A replica elsewhere is not by itself a tested failover."},
    {"id": "database.backup-recorded", "version": "1", "title": "A backup of the data store is recorded", "severity": "high", "applies_to": ["DatabaseInstance", "CacheService"],
     "check": {"kind": "relation", "predicate": "snapshotOf", "direction": "in", "from_class": "Backup", "absence": "unknown"},
     "remediation": "Confirm with the owner that backups exist; if a backup source is not connected, connect it."},
    {"id": "database.restore-tested", "version": "1", "title": "A restore of the data store has been tested and passed", "severity": "medium",
     "applies_to": ["DatabaseInstance", "Replica"],
     "check": {"kind": "relation", "predicate": "restoreTestOf", "direction": "in", "from_class": "RestoreTest", "absence": "unknown",
               "attribute": "outcome", "pass": ["passed", "pass", "succeeded", "success"], "fail": ["failed", "fail"]},
     "remediation": "Schedule a restore test; a backup that was never restored is unproven."},
    {"id": "ownership.owner-recorded", "version": "1", "title": "Services and databases have a recorded owner", "severity": "low",
     "applies_to": ["Microservice", "DatabaseInstance"],
     "check": {"kind": "relation", "predicate": "ownedBy", "direction": "out", "absence": "fail"},
     "remediation": "Record the owning team; ownership decides who approves changes and who is paged."},
    {"id": "workload.more-than-one-replica", "version": "1", "title": "Deployments ask for more than one replica", "severity": "low", "applies_to": ["Deployment"],
     "check": {"kind": "number-at-least", "attribute": "spec_replicas", "minimum": 2},
     "remediation": "Ask the owner whether one replica is intended. More than one replica is not by itself spread across hosts or zones."},
    {"id": "kubernetes.version-supported", "version": "1", "title": "Clusters run a supported Kubernetes version", "severity": "medium", "applies_to": ["Cluster"],
     "check": {"kind": "parameter-list", "attributes": ["kubernetes_version", "version"], "parameter": "supported_kubernetes_minors", "match": "minor"},
     "remediation": "Plan an upgrade with the cluster's owner."},
]
PARAMETERS = {"supported_kubernetes_minors": "list of minor versions the caller considers supported, e.g. [\"1.33\", \"1.34\"]. There is no default: "
                                             "which versions are supported changes over time and is not asserted here.",
              "stale_after_s": f"age above which a recorded fact is reported as stale (default {DEFAULT_STALE_AFTER_S})"}


class Refused(ValueError):
    """The request is understood and not allowed."""


def _norm(value) -> str:
    return str(value).strip().lower()


def _judge(value, check: dict) -> tuple[str, str]:
    if value is None:
        return "unknown", "the fact is not recorded"
    v = _norm(value)
    if v in check["pass"]:
        return "pass", f"recorded value {value!r}"
    if v in check["fail"]:
        return "fail", f"recorded value {value!r}"
    return "unknown", f"recorded value {value!r} is not one the rule recognizes"


def evaluate(view, *, rule_ids: list[str] | None = None, parameters: dict | None = None, importance: dict | None = None,
             exceptions: list[dict] | None = None, coverage_gaps: list[dict] | None = None) -> dict:
    """Every selected rule against every resource of the view. `importance` maps a resource id to the number of things
    that rely on it; `exceptions` are the active ones; `coverage_gaps` are source scans that did not complete."""
    parameters = parameters or {}
    unknown_parameters = sorted(set(parameters) - set(PARAMETERS))
    if unknown_parameters:
        raise Refused(f"unknown parameters {unknown_parameters}")
    rules = [r for r in RULES if rule_ids is None or r["id"] in rule_ids]
    if rule_ids is not None and len(rules) != len(set(rule_ids)):
        raise Refused(f"unknown rule ids {sorted(set(rule_ids) - {r['id'] for r in RULES})}")
    stale_after = float(parameters.get("stale_after_s", DEFAULT_STALE_AFTER_S))
    if stale_after <= 0:
        raise Refused("stale_after_s is positive")
    incoming: dict[tuple[str, str], list[dict]] = {}
    outgoing: dict[tuple[str, str], list[dict]] = {}
    for e in view.edges:
        outgoing.setdefault((e["subject_id"], e["predicate"]), []).append(e)
        incoming.setdefault((e["object_id"], e["predicate"]), []).append(e)
    excepted = {(x["rule_id"], x["resource_id"]): x for x in exceptions or []}
    known_at = parse_ts(view.known_at)
    results = []
    for rule in rules:
        check = rule["check"]
        for node in sorted(view.nodes.values(), key=lambda n: n.id):
            if not node.present:
                continue
            if node.cls not in rule["applies_to"]:
                continue
            evidence: list[dict] = []
            newest = max((s["recorded_from"] for s in node.sources), default=None)
            if check["kind"] == "attribute":
                status, why = _judge(node.attrs.get(check["attribute"]), check)
                evidence = [{"source": s["source"], "assertion_id": s["assertion_id"], "recorded_from": s["recorded_from"]} for s in node.sources[:5]]
            elif check["kind"] == "relation":
                edges = (incoming if check["direction"] == "in" else outgoing).get((node.id, check["predicate"]), [])
                others = [view.nodes.get(e["subject_id"] if check["direction"] == "in" else e["object_id"]) for e in edges]
                others = [o for o in others if o is not None and o.present and ("from_class" not in check or o.cls == check["from_class"])]
                if not others:
                    status = check["absence"]
                    why = f"no {check['predicate']} relationship is recorded" + ("; that does not show there is none" if status == "unknown" else "")
                elif "attribute" in check:
                    verdicts = [_judge(o.attrs.get(check["attribute"]), check) for o in others]
                    status = "pass" if any(v[0] == "pass" for v in verdicts) else "fail" if any(v[0] == "fail" for v in verdicts) else "unknown"
                    why = "; ".join(sorted({v[1] for v in verdicts}))
                else:
                    status, why = "pass", f"{len(others)} recorded"
                evidence = [{"related": o.id, "label": o.label, "class": o.cls} for o in others[:5]]
                newest = max([newest or "", *[s["recorded_from"] for o in others for s in o.sources]]) or None
            elif check["kind"] == "number-at-least":
                raw = node.attrs.get(check["attribute"])
                if raw is None or isinstance(raw, bool) or not isinstance(raw, (int, float)):
                    status, why = "unknown", f"{check['attribute']} is not recorded as a number"
                else:
                    status = "pass" if raw >= check["minimum"] else "fail"
                    why = f"{check['attribute']} is recorded as {raw:g}; the rule asks for at least {check['minimum']}"
                evidence = [{"source": s["source"], "assertion_id": s["assertion_id"], "recorded_from": s["recorded_from"]} for s in node.sources[:5]]
            elif check["kind"] == "replica-placement":
                replicas = [o for o in (view.nodes.get(e["object_id"]) for e in outgoing.get((node.id, check["predicate"]), [])) if o is not None and o.present]
                copies = [node, *replicas]
                where = {c.id: sorted({e["object_id"] for p in check["placements"] for e in outgoing.get((c.id, p), [])}) for c in copies}
                if not replicas:
                    status, why = "unknown", "no replica is recorded; that does not show there is none"
                elif any(not places for places in where.values()):
                    status, why = "unknown", f"{sum(1 for v in where.values() if not v)} of {len(copies)} copies have no recorded placement, so nothing is concluded"
                else:
                    distinct = sorted({p for places in where.values() for p in places})
                    status = "fail" if len(distinct) == 1 else "pass"
                    why = (f"the instance and its {len(replicas)} replicas are all recorded in one place" if status == "fail"
                           else f"the instance and its {len(replicas)} replicas are recorded in {len(distinct)} places")
                evidence = [{"related": c.id, "label": c.label, "class": c.cls, "placements": where[c.id]} for c in copies[:5]]
                newest = max([newest or "", *[s["recorded_from"] for o in replicas for s in o.sources]]) or None
            else:
                allowed = parameters.get(check["parameter"])
                value = next((node.attrs[a] for a in check["attributes"] if node.attrs.get(a) is not None), None)
                if not isinstance(allowed, list) or not allowed:
                    status, why = "unknown", f"no {check['parameter']} was given, so nothing is concluded"
                elif value is None:
                    status, why = "unknown", "the version is not recorded"
                else:
                    minor = ".".join(str(value).lstrip("v").split(".")[:2])
                    status = "pass" if minor in {str(a) for a in allowed} else "fail"
                    why = f"recorded version {value!r} is minor {minor}; the caller's supported list is {sorted(map(str, allowed))}"
                evidence = [{"source": s["source"], "assertion_id": s["assertion_id"], "recorded_from": s["recorded_from"]} for s in node.sources[:5]]
            age = None if newest is None else (known_at - parse_ts(newest)).total_seconds()
            if status in ("pass", "fail") and age is not None and age > stale_after:
                status, why = "stale", f"{why}; recorded {age:.0f} s before the time asked about, older than {stale_after:.0f} s"
            relied_on = (importance or {}).get(node.id, 0)
            exposed = _norm(node.attrs.get("public_access", "")) in ("blob", "container", "public", "true", "allusers", "public-read", "public-read-write")
            exception = excepted.get((rule["id"], node.id)) if status == "fail" else None
            results.append({
                "rule_id": rule["id"], "rule_version": rule["version"], "resource_id": node.id, "label": node.label, "class": node.cls, "provider": node.provider,
                "status": status, "reason": why, "severity": rule["severity"], "evidence": evidence, "evidence_age_s": age,
                "relied_on_by": relied_on, "publicly_exposed": exposed if "public_access" in node.attrs else None,
                "priority": round(SEVERITY_WEIGHT[rule["severity"]] * (2.0 if exposed else 1.0) * (1.0 + min(relied_on, 20) / 10.0), 3) if status == "fail" else None,
                "exception": None if exception is None else {k: exception[k] for k in ("exception_id", "owner", "justification", "expires_at")},
                "remediation_suggestion": rule["remediation"] if status == "fail" else None})
    order = {"fail": 0, "stale": 1, "unknown": 2, "pass": 3}
    results.sort(key=lambda r: (order[r["status"]], r["exception"] is not None, -(r["priority"] or 0), r["rule_id"], r["resource_id"]))
    by_rule = {r["id"]: dict.fromkeys(STATUSES, 0) | {"excepted": 0} for r in rules}
    for row in results:
        by_rule[row["rule_id"]][row["status"]] += 1
        by_rule[row["rule_id"]]["excepted"] += row["exception"] is not None
    present = [n for n in view.nodes.values() if n.present]
    for rule in rules:
        by_rule[rule["id"]]["not_applicable"] = sum(1 for n in present if n.cls not in rule["applies_to"])
    totals = {s: sum(b[s] for b in by_rule.values()) for s in ("pass", "fail", "unknown", "stale")}
    decided = totals["pass"] + totals["fail"]
    return {"pack": PACK, "tenant": view.tenant_id, "valid_at": view.valid_at, "known_at": view.known_at, "parameters": parameters, "results": results,
            "summary": {"by_rule": by_rule, "totals": totals, "excepted": sum(b["excepted"] for b in by_rule.values()),
                        "decided_share": decided / (decided + totals["unknown"] + totals["stale"]) if results else None,
                        "note": "Counts of rule answers on recorded facts. Not a compliance statement: unknown and stale answers are not passes, "
                                "and no certification is claimed or implied."},
            "coverage_gaps": [dict(g) | {"meaning": "this source did not complete its scan: resources of this kind may be missing or out of date, and nothing is concluded from their absence"}
                              for g in coverage_gaps or []],
            "limitations": ["Rules read recorded facts only. Nothing was scanned, probed or tested.", "A failed rule is not evidence of an exploitable weakness.",
                            "A rule the pack does not contain was not checked; a passing pack is not a secure estate."]}


# ------------------------------------------------------------------------------------------------ exceptions
def add_exception(db: Database, tenant: str, *, rule_id: str, resource_id: str, owner: str, justification: str, actor: str, now: str, expires_at: str) -> dict:
    """Accept one rule's failure on one resource until `expires_at`. The resource must be the tenant's own."""
    if rule_id not in {r["id"] for r in RULES}:
        raise Refused("unknown rule")
    if not owner.strip() or not justification.strip():
        raise Refused("an exception names an owner and a justification")
    if db.one("SELECT 1 AS x FROM resources WHERE tenant_id = ? AND resource_id = ?", (tenant, resource_id)) is None:
        raise LookupError("resource not found")
    now, expires_at = norm_ts(now), norm_ts(expires_at)
    if not now < expires_at <= norm_ts((parse_ts(now) + timedelta(days=MAX_EXCEPTION_DAYS)).isoformat()):
        raise Refused(f"an exception expires in the future, at most {MAX_EXCEPTION_DAYS} days from now")
    row = {"tenant_id": tenant, "exception_id": hashlib.sha256(f"{tenant}\x1f{rule_id}\x1f{resource_id}\x1f{now}".encode()).hexdigest()[:16], "rule_id": rule_id,
           "resource_id": resource_id, "owner": owner.strip(), "justification": justification.strip(), "created_by": actor, "created_at": now, "expires_at": expires_at}
    db.insert("posture_exceptions", row)
    return {k: v for k, v in row.items() if k != "tenant_id"} | {"active": True}


def exceptions(db: Database, tenant: str, now: str, *, active_only: bool = False) -> list[dict]:
    rows = db.query("SELECT * FROM posture_exceptions WHERE tenant_id = ? ORDER BY created_at DESC, exception_id", (tenant,))
    out = [{k: v for k, v in r.items() if k != "tenant_id"} | {"active": r["expires_at"] > norm_ts(now)} for r in rows]
    return [r for r in out if r["active"]] if active_only else out


# ------------------------------------------------------------------------------------------------ recorded evaluations
MAX_RECORDED_ANSWERS = 100_000
_LISTED_CHANGES = 50


def _changes(before: dict[tuple[str, str], str], after: dict[tuple[str, str], str]) -> dict:
    """What differs between two sets of answers. A failure that is no longer evaluated is reported as that, never as resolved."""
    groups: dict[str, list[dict]] = {"new_failures": [], "resolved": [], "no_longer_evaluated": [], "no_longer_decided": []}
    for key in sorted(set(before) | set(after)):
        was, now = before.get(key), after.get(key)
        item = {"rule_id": key[0], "resource_id": key[1], "was": was or "not evaluated", "now": now or "not evaluated"}
        if now == "fail" and was != "fail":
            groups["new_failures"].append(item)
        elif was == "fail" and now == "pass":
            groups["resolved"].append(item)
        elif was == "fail" and now is None:
            groups["no_longer_evaluated"].append(item)
        elif was in ("pass", "fail") and now in ("unknown", "stale"):
            groups["no_longer_decided"].append(item)
    return {"counts": {k: len(v) for k, v in groups.items()}, **{k: v[:_LISTED_CHANGES] for k, v in groups.items()}, "listed_at_most": _LISTED_CHANGES,
            "meaning": {"resolved": "a recorded failure now answers pass", "no_longer_evaluated": "a recorded failure has no answer now, because the resource or the rule "
                        "is no longer in the evaluation; this is not a pass", "no_longer_decided": "an answer that was pass or fail is now unknown or stale"}}


def _record(row: dict, *, answers: bool = False) -> dict:
    doc = json.loads(row["document"])
    out = {k: row[k] for k in ("evaluation_id", "recorded_at", "recorded_by", "valid_at", "known_at", "answers_digest")}
    out |= {"pack": {"id": row["pack_id"], "version": row["pack_version"]}, "rule_ids": doc["rule_ids"], "parameters": doc["parameters"], "totals": doc["totals"],
            "excepted": doc["excepted"], "answers_recorded": len(doc["answers"]), "since_previous": doc["since_previous"]}
    return out | ({"answers": [dict(zip(("rule_id", "resource_id", "status", "excepted"), a, strict=True)) for a in doc["answers"]]} if answers else {})


def record_evaluation(db: Database, tenant: str, *, actor: str, now: str, evaluation: dict, rule_ids: list[str]) -> dict:
    """Keep one evaluation with every answer, and say what changed since the last kept one. Recording the same
    answers for the same times again returns the first record."""
    results = evaluation["results"]
    if len(results) > MAX_RECORDED_ANSWERS:
        raise Refused(f"an evaluation with more than {MAX_RECORDED_ANSWERS} answers is not recorded; narrow it by rule")
    answers: list[list] = sorted([str(r["rule_id"]), str(r["resource_id"]), str(r["status"]), r["exception"] is not None] for r in results)
    basis = {"pack": evaluation["pack"], "rule_ids": sorted(rule_ids), "parameters": evaluation["parameters"]}
    digest = hashlib.sha256(json.dumps(basis | {"answers": answers}, sort_keys=True).encode()).hexdigest()
    valid_at, known_at, now = norm_ts(evaluation["valid_at"]), norm_ts(evaluation["known_at"]), norm_ts(now)
    evaluation_id = "pev_" + hashlib.sha256(f"{tenant}\x1f{valid_at}\x1f{known_at}\x1f{digest}".encode()).hexdigest()[:20]
    with db.transaction():
        known = db.one("SELECT * FROM posture_evaluations WHERE tenant_id = ? AND evaluation_id = ?", (tenant, evaluation_id))
        if known is not None:
            return _record(known) | {"repeated": True}
        previous = db.one("SELECT * FROM posture_evaluations WHERE tenant_id = ? ORDER BY recorded_at DESC, evaluation_id DESC LIMIT 1", (tenant,))
        since: dict = {"previous": None, "comparable": False, "reason": "this is the first recorded evaluation"}
        if previous is not None:
            before = json.loads(previous["document"])
            same_basis = {"pack": {"id": previous["pack_id"], "version": previous["pack_version"]}, "rule_ids": before["rule_ids"], "parameters": before["parameters"]} \
                == {"pack": {k: evaluation["pack"][k] for k in ("id", "version")}, "rule_ids": basis["rule_ids"], "parameters": basis["parameters"]}
            since = {"previous": previous["evaluation_id"], "previous_recorded_at": previous["recorded_at"], "comparable": same_basis,
                     "reason": None if same_basis else "the pack version, the rules or the parameters differ, so a difference in answers would not be a change in the estate"}
            if same_basis:
                since |= {"unchanged": previous["answers_digest"] == digest,
                          **_changes({(str(a[0]), str(a[1])): str(a[2]) for a in before["answers"]}, {(str(a[0]), str(a[1])): str(a[2]) for a in answers})}
        document = {"rule_ids": basis["rule_ids"], "parameters": basis["parameters"], "totals": evaluation["summary"]["totals"],
                    "excepted": evaluation["summary"]["excepted"], "answers": answers, "since_previous": since}
        db.insert("posture_evaluations", {"tenant_id": tenant, "evaluation_id": evaluation_id, "recorded_at": now, "recorded_by": actor, "valid_at": valid_at,
                                          "known_at": known_at, "pack_id": evaluation["pack"]["id"], "pack_version": evaluation["pack"]["version"],
                                          "answers_digest": digest, "document": json.dumps(document, sort_keys=True)})
    made = db.one("SELECT * FROM posture_evaluations WHERE tenant_id = ? AND evaluation_id = ?", (tenant, evaluation_id))
    assert made is not None
    return _record(made) | {"repeated": False}


def recorded_evaluations(db: Database, tenant: str) -> list[dict]:
    """Kept evaluations, newest first, without their answers."""
    return [_record(r) for r in db.query("SELECT * FROM posture_evaluations WHERE tenant_id = ? ORDER BY recorded_at DESC, evaluation_id DESC", (tenant,))]


def recorded_evaluation(db: Database, tenant: str, evaluation_id: str) -> dict | None:
    row = db.one("SELECT * FROM posture_evaluations WHERE tenant_id = ? AND evaluation_id = ?", (tenant, evaluation_id))
    return None if row is None else _record(row, answers=True)
