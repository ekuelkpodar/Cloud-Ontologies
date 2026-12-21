"""Kubernetes mapper (brief §6.2): allowlisted kinds, identity by UID, owner references by UID.

* Identity is (cluster UID, apiVersion/kind, metadata.uid). namespace/name is an alias, never a key:
  a re-created Deployment with the same name is a different resource.
* Ownership follows ownerReferences[].uid. A Service selector yields `selects` (configuration);
  it is never evidence of successful requests.
* Secrets are refused outright. Only allowlisted fields are kept; labels are data, never instructions.
"""

from __future__ import annotations

import hashlib
from typing import Any

from ucio.temporal import norm_ts

PACK_VERSION = "kubernetes-1.0.0"
SOURCE = "fixture.kubernetes"
ALLOWED_KINDS = {
    ("v1", "Namespace"): "Namespace", ("apps/v1", "Deployment"): "Deployment", ("apps/v1", "ReplicaSet"): "ReplicaSet",
    ("v1", "Pod"): "Pod", ("v1", "Service"): "Service", ("discovery.k8s.io/v1", "EndpointSlice"): "EndpointSlice",
    ("autoscaling/v2", "HorizontalPodAutoscaler"): "Autoscaler", ("v1", "Node"): "VirtualHost",
}
ALLOWLISTS = {
    "v1/Namespace": {"name", "phase"},
    "apps/v1/Deployment": {"name", "namespace", "spec_replicas", "ready_replicas", "available_replicas", "generation",
                           "observed_generation", "resource_version", "app_label", "cpu_request_millicores", "image_digest"},
    "apps/v1/ReplicaSet": {"name", "namespace", "spec_replicas", "ready_replicas"},
    "v1/Pod": {"name", "namespace", "phase", "ready", "node_name", "app_label"},
    "v1/Service": {"name", "namespace", "type", "selector"},
    "discovery.k8s.io/v1/EndpointSlice": {"name", "namespace", "endpoints_total", "endpoints_ready"},
    "autoscaling/v2/HorizontalPodAutoscaler": {"name", "namespace", "min_replicas", "max_replicas", "target_cpu_utilization",
                                               "current_replicas", "desired_replicas", "scale_down_stabilization_seconds"},
    "v1/Node": {"name", "ready", "zone"},
    "kubernetes/Cluster": {"name", "version"},
}
FAMILY = "Kubernetes workload"


def _kind_key(obj: dict) -> str:
    return f"{obj.get('apiVersion')}/{obj.get('kind')}"


def _ref(cluster_uid: str, kind: str, uid: str) -> dict:
    return {"provider": "kubernetes", "native_kind": kind, "native_id": uid, "scope": cluster_uid}


def _cpu_millicores(value) -> int | None:
    if not isinstance(value, str):
        return None
    return int(value[:-1]) if value.endswith("m") else int(float(value) * 1000)


def map_objects(objects: list[dict], *, tenant_id: str, cluster_uid: str, cluster_name: str, observed_at: str,
                cluster_version: str | None = None) -> tuple[list[dict], dict]:
    """Return (envelopes, stats). Objects of kinds outside the allowlist are counted, not ingested."""
    observed_at = norm_ts(observed_at)
    stats: dict[str, Any] = {"skipped_kinds": {}, "refused_secrets": 0, "unresolved_owner": 0, "unresolved_scale_target": 0}
    scope = f"cluster/{cluster_uid}"
    by_uid = {o["metadata"]["uid"]: o for o in objects if o.get("metadata", {}).get("uid")}
    namespaces = {o["metadata"]["name"]: o["metadata"]["uid"] for o in objects if _kind_key(o) == "v1/Namespace"}
    nodes = {o["metadata"]["name"]: o["metadata"]["uid"] for o in objects if _kind_key(o) == "v1/Node"}
    by_name = {(_kind_key(o), o["metadata"].get("namespace"), o["metadata"]["name"]): o["metadata"]["uid"]
               for o in objects if o.get("metadata", {}).get("uid")}

    def envelope(kind, uid, canonical, attributes, links, operation="upsert"):
        digest = hashlib.sha256(f"{kind}|{uid}|{observed_at}|{operation}".encode()).hexdigest()[:20]
        return {"schema_version": "1.0.0", "event_id": f"k8s:{digest}", "tenant_id": tenant_id, "source": SOURCE,
                "source_scope": scope, "observed_at": observed_at, "operation": operation, "native_kind": kind,
                "native_id": uid, "identity": {"provider": "kubernetes", "scope": cluster_uid},
                "canonical_class": canonical, "attributes": attributes, "links": links, "evidence_kind": "observed",
                "mapping_version": PACK_VERSION}

    out = [envelope("kubernetes/Cluster", cluster_uid, "Cluster", {"name": cluster_name, "version": cluster_version}, [])]
    for obj in objects:
        key: tuple[Any, Any] = (obj.get("apiVersion"), obj.get("kind"))
        if obj.get("kind") == "Secret":
            stats["refused_secrets"] += 1
            continue
        canonical = ALLOWED_KINDS.get(key)
        if canonical is None:
            name = _kind_key(obj)
            stats["skipped_kinds"][name] = stats["skipped_kinds"].get(name, 0) + 1
            continue
        meta, spec, status = obj["metadata"], obj.get("spec", {}), obj.get("status", {})
        kind, uid = _kind_key(obj), meta["uid"]
        if meta.get("deletionTimestamp") and obj.get("deleted"):
            out.append(envelope(kind, uid, canonical, {}, [], operation="delete"))
            continue
        attrs: dict = {"name": meta["name"]}
        links: list[dict] = []
        if meta.get("namespace"):
            attrs["namespace"] = meta["namespace"]
        owners = meta.get("ownerReferences") or []
        for owner in owners:  # ownership is by UID, never by name
            owner_obj = by_uid.get(owner.get("uid"))
            if owner_obj is None:
                stats["unresolved_owner"] += 1
            links.append({"predicate": "partOf", "target": _ref(cluster_uid, f"{owner.get('apiVersion')}/{owner.get('kind')}", owner["uid"])})
        if not owners:
            if kind == "v1/Namespace":
                links.append({"predicate": "partOf", "target": _ref(cluster_uid, "kubernetes/Cluster", cluster_uid)})
            elif kind == "v1/Node":
                links.append({"predicate": "partOf", "target": _ref(cluster_uid, "kubernetes/Cluster", cluster_uid)})
            elif meta.get("namespace") in namespaces:
                links.append({"predicate": "partOf", "target": _ref(cluster_uid, "v1/Namespace", namespaces[meta["namespace"]])})
        labels = meta.get("labels") or {}
        if kind == "v1/Namespace":
            attrs["phase"] = status.get("phase")
        elif kind == "apps/v1/Deployment":
            container = ((spec.get("template") or {}).get("spec") or {}).get("containers", [{}])[0]
            attrs.update(spec_replicas=spec.get("replicas"), ready_replicas=status.get("readyReplicas", 0),
                         available_replicas=status.get("availableReplicas", 0), generation=meta.get("generation"),
                         observed_generation=status.get("observedGeneration"), resource_version=meta.get("resourceVersion"),
                         app_label=labels.get("app.kubernetes.io/name"),
                         cpu_request_millicores=_cpu_millicores(((container.get("resources") or {}).get("requests") or {}).get("cpu")),
                         image_digest=(container.get("image") or "").split("@")[-1] if "@" in (container.get("image") or "") else None)
        elif kind == "apps/v1/ReplicaSet":
            attrs.update(spec_replicas=spec.get("replicas"), ready_replicas=status.get("readyReplicas", 0))
        elif kind == "v1/Pod":
            ready = next((c.get("status") == "True" for c in status.get("conditions", []) if c.get("type") == "Ready"), None)
            attrs.update(phase=status.get("phase"), ready=ready, node_name=spec.get("nodeName"),
                         app_label=labels.get("app.kubernetes.io/name"))
            if spec.get("nodeName") in nodes:
                links.append({"predicate": "hostedOn", "target": _ref(cluster_uid, "v1/Node", nodes[spec["nodeName"]])})
        elif kind == "v1/Service":
            selector = spec.get("selector") or {}
            attrs.update(type=spec.get("type"), selector=selector)
            if selector:  # configuration link only: a matching selector does not prove successful requests
                for other in objects:
                    if _kind_key(other) == "v1/Pod" and other["metadata"].get("namespace") == meta.get("namespace") \
                            and all((other["metadata"].get("labels") or {}).get(k) == v for k, v in selector.items()):
                        links.append({"predicate": "selects", "target": _ref(cluster_uid, "v1/Pod", other["metadata"]["uid"]),
                                      "evidence_kind": "declared"})
        elif kind == "discovery.k8s.io/v1/EndpointSlice":
            endpoints = obj.get("endpoints") or []
            attrs.update(endpoints_total=len(endpoints),
                         endpoints_ready=sum(1 for e in endpoints if (e.get("conditions") or {}).get("ready") is True))
            service_uid = by_name.get(("v1/Service", meta.get("namespace"), labels.get("kubernetes.io/service-name")))
            if service_uid and not owners:
                links = [{"predicate": "partOf", "target": _ref(cluster_uid, "v1/Service", service_uid)}]
        elif kind == "autoscaling/v2/HorizontalPodAutoscaler":
            behavior = ((spec.get("behavior") or {}).get("scaleDown") or {})
            target = next((m["resource"]["target"].get("averageUtilization") for m in spec.get("metrics", [])
                           if m.get("type") == "Resource" and m["resource"].get("name") == "cpu"), None)
            attrs.update(min_replicas=spec.get("minReplicas"), max_replicas=spec.get("maxReplicas"),
                         target_cpu_utilization=target, current_replicas=status.get("currentReplicas"),
                         desired_replicas=status.get("desiredReplicas"),
                         scale_down_stabilization_seconds=behavior.get("stabilizationWindowSeconds"))
        elif kind == "v1/Node":
            ready = next((c.get("status") == "True" for c in status.get("conditions", []) if c.get("type") == "Ready"), None)
            attrs.update(ready=ready, zone=labels.get("topology.kubernetes.io/zone"))
        out.append(envelope(kind, uid, canonical, attrs, links))
    # A reconciler that targets a Deployment manages it (used to detect a competing controller).
    for obj in objects:
        if _kind_key(obj) != "autoscaling/v2/HorizontalPodAutoscaler":
            continue
        ref = obj.get("spec", {}).get("scaleTargetRef") or {}
        target_uid = by_name.get((f"{ref.get('apiVersion')}/{ref.get('kind')}", obj["metadata"].get("namespace"), ref.get("name")))
        if target_uid is None:
            stats["unresolved_scale_target"] += 1
            continue
        digest = hashlib.sha256(f"managedBy|{target_uid}|{obj['metadata']['uid']}|{observed_at}".encode()).hexdigest()[:20]
        out.append({"schema_version": "1.0.0", "event_id": f"k8s:{digest}", "tenant_id": tenant_id, "source": SOURCE,
                    "source_scope": scope, "observed_at": observed_at, "operation": "claim",
                    "native_kind": f"{ref.get('apiVersion')}/{ref.get('kind')}", "native_id": target_uid,
                    "identity": {"provider": "kubernetes", "scope": cluster_uid}, "canonical_class": "Deployment",
                    "attributes": {"predicate": "managedBy",
                                   "object": _ref(cluster_uid, "autoscaling/v2/HorizontalPodAutoscaler", obj["metadata"]["uid"])},
                    "links": [], "evidence_kind": "observed", "mapping_version": PACK_VERSION})
    return out, stats


def coverage() -> list[dict]:
    return [{"pack": "kubernetes", "version": PACK_VERSION, "provider": "kubernetes", "native_kind": f"{api}/{kind}",
             "family": FAMILY, "canonical_class": canonical, "api": {"name": "Kubernetes API", "version": api},
             "status": "type-verified", "fixture": "fixtures/raw/kubernetes/freight-cluster.json",
             "unsupported_fields": ["everything outside the attribute allowlist", "Secret (refused)", "ConfigMap data"],
             "provenance": ["https://kubernetes.io/docs/concepts/overview/working-with-objects/owners-dependents/"]}
            for (api, kind), canonical in ALLOWED_KINDS.items()]
