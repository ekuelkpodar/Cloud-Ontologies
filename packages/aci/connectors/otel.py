"""OpenTelemetry-shaped span mapper (brief §6.2).

Client spans are aggregated per (caller, peer) and window into an observed `calls` claim that
is valid only for its window. A trace never creates a dependency: candidates are derived later
by rule R-CALL-CANDIDATE and stay awaiting review. Peers are resolved only through the
declared resolution table; an address is never used as a key, so address-only peers stay
unresolved and are counted.
"""

from __future__ import annotations

import hashlib
from typing import Any

from ucio.temporal import norm_ts, parse_ts

from ..ingestion.envelope import make_claim

SOURCE = "fixture.otel"
PACK_VERSION = "otel-1.0.0"
# The name of the service on the other side of a client span. Semantic conventions 1.46.0 (read 2026-12-22) name it
# `server.service.name` and mark `service.peer.name` and `peer.service` as deprecated in its favour; all three are
# accepted, current name first, because recorded data and older instrumentation still carry the earlier ones.
PEER_ATTRIBUTES = ("server.service.name", "service.peer.name", "peer.service")


def map_spans(doc: dict, *, tenant_id: str) -> tuple[list[dict], dict]:
    window = doc["window"]
    start, end = norm_ts(window["start"]), norm_ts(window["end"])
    seconds = (parse_ts(end) - parse_ts(start)).total_seconds()
    resolution = doc.get("resolution", {})
    pairs: dict[tuple[str, str], dict] = {}
    stats: dict[str, Any] = {"spans": 0, "client_spans": 0, "unresolved_peer_spans": 0, "unresolved_peers": {}, "outside_window": 0,
                             "peer_attributes": {}}
    for span in doc.get("spans", []):
        stats["spans"] += 1
        if span.get("kind") != "CLIENT":
            continue
        stats["client_spans"] += 1
        if not (start <= norm_ts(span["start_time"]) < end):
            stats["outside_window"] += 1
            continue
        attrs = span.get("attributes", {})
        service = attrs.get("service.name")
        named = {key: attrs[key] for key in PEER_ATTRIBUTES if attrs.get(key)}
        peer = next(iter(named.values()), None)
        if len(set(named.values())) > 1:  # two names for the other side that disagree: count it, never pick one
            stats["unresolved_peer_spans"] += 1
            stats["unresolved_peers"]["conflicting peer attributes"] = stats["unresolved_peers"].get("conflicting peer attributes", 0) + 1
            continue
        if service is None or peer is None or service not in resolution or peer not in resolution:
            stats["unresolved_peer_spans"] += 1
            label = "address-only peer" if peer is None else "unknown service identifier"
            stats["unresolved_peers"][label] = stats["unresolved_peers"].get(label, 0) + 1
            continue
        for key in named:
            stats["peer_attributes"][key] = stats["peer_attributes"].get(key, 0) + 1
        agg = pairs.setdefault((service, peer), {"spans": 0, "errors": 0})
        agg["spans"] += 1
        agg["errors"] += 1 if span.get("status") == "ERROR" else 0
    envelopes = []
    for (service, peer), agg in sorted(pairs.items()):
        digest = hashlib.sha256(f"{service}|{peer}|{start}|{end}".encode()).hexdigest()[:20]
        envelopes.append(make_claim(
            tenant_id=tenant_id, source=SOURCE, source_scope="traces", subject=resolution[service], predicate="calls",
            obj=resolution[peer], observed_at=start, valid_to=end, event_id=f"otel:{digest}", mapping_version=PACK_VERSION,
            evidence_kind="observed", span_count=agg["spans"], error_count=agg["errors"],
            sample_coverage=doc.get("sample_rate"), window_seconds=seconds,
            retention_seconds=doc.get("retention_seconds")))
    return envelopes, stats
