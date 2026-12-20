"""Deterministic fixture loader: replays fixtures/manifest.json with an injected clock.

Nothing here opens a network connection. Every source is a file under fixtures/.
"""

from __future__ import annotations

import json
from pathlib import Path

from ucio.paths import fixtures_dir
from ucio.temporal import FixedClock, norm_ts

from ..connectors import billing, kubernetes, otel, terraform
from ..connectors.collect import Collector, RecordedTransport
from ..connectors.mapping import load_packs
from ..connectors.registry import default_allowlists
from ..graph.inference import run_call_candidates
from ..graph.projection import Projector
from ..store import metrics
from ..store.db import Database
from .envelope import Envelope, Ref
from .pipeline import IngestContext, Pipeline


class FixtureLoader:
    def __init__(self, db: Database, clock: FixedClock | None = None, root: Path | None = None):
        self.db = db
        self.root = Path(root) if root else fixtures_dir()
        self.manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        self.clock = clock or FixedClock(self.manifest["now"])
        self.pipeline = Pipeline(db, self.clock, default_allowlists())
        self.projector = Projector(db, self.clock)

    def steps(self, packs: list[str] | None = None, until: str | None = None, tenants: list[str] | None = None) -> list[dict]:
        out = []
        for name, steps in self.manifest["packs"].items():
            if packs and name not in packs:
                continue
            out += [{**s, "pack_group": name} for s in steps]
        out = [s for s in out if (not tenants or s["tenant"] in tenants) and (until is None or norm_ts(s["at"]) <= norm_ts(until))]
        return sorted(out, key=lambda s: norm_ts(s["at"]))

    def run(self, packs: list[str] | None = None, until: str | None = None, tenants: list[str] | None = None,
            set_now: bool = True) -> dict:
        results = []
        for step in self.steps(packs, until, tenants):
            self.clock.set(step["at"])
            results.append({"at": step["at"], "tenant": step["tenant"], "kind": step["kind"], "file": step["file"],
                            **self.run_step(step)})
        if set_now:
            self.clock.set(until or self.manifest["now"])
        inference = {t: run_call_candidates(self.db, t, self.clock.now()) for t in sorted({s["tenant"] for s in results})}
        projected = self.projector.run()
        return {"steps": results, "inference": inference, "projected_outbox_rows": projected, "now": self.clock.now()}

    def run_step(self, step: dict) -> dict:
        ctx = IngestContext(step["tenant"], actor="fixture-loader")
        path = self.root / step["file"]
        kind = step["kind"]
        if kind == "recording":
            recording = json.loads(path.read_text(encoding="utf-8"))
            pack = load_packs()[step["pack"]]
            collector = Collector(self.pipeline, pack, RecordedTransport(recording))
            result = collector.collect(ctx, scope=recording["scope"], kinds=step.get("kinds") or list(recording["kinds"]),
                                       scan_id=step["scan_id"], observed_at=recording["captured_at"])
            return {"report": result.report.as_dict(), "coverage": result.coverage, "requests": result.requests,
                    "backoffs": result.backoffs, "tombstoned": result.tombstoned}
        if kind == "kubernetes":
            doc = json.loads(path.read_text(encoding="utf-8"))
            cluster = doc["cluster"]
            envelopes, stats = kubernetes.map_objects(doc["objects"], tenant_id=ctx.tenant_id, cluster_uid=cluster["uid"],
                                                      cluster_name=cluster["name"], cluster_version=cluster.get("version"),
                                                      observed_at=doc["observed_at"])
            report = self.pipeline.ingest(ctx, envelopes)
            seen: dict[str, set[str]] = {}
            for e in envelopes:
                if e["operation"] == "upsert":
                    seen.setdefault(e["native_kind"], set()).add(Envelope.model_validate(e).subject_ref().resource_id(ctx.tenant_id))
            tombstoned = 0
            for native_kind, ids in sorted(seen.items()):  # a full list per kind is a complete scan of that kind
                tombstoned += self.pipeline.record_scan(
                    ctx, source=kubernetes.SOURCE, scope=f"cluster/{cluster['uid']}", native_kind=native_kind,
                    scan_id=f"k8s-{norm_ts(doc['observed_at'])}", status="complete", started_at=self.clock.now(),
                    records=len(ids), seen_resource_ids=ids, observed_at=norm_ts(doc["observed_at"]))
            return {"report": report.as_dict(), "stats": stats, "tombstoned": tombstoned}
        if kind == "envelopes":
            return {"report": self.pipeline.ingest(ctx, json.loads(path.read_text(encoding="utf-8"))).as_dict()}
        if kind == "terraform":
            envelopes, stats = terraform.map_plan(json.loads(path.read_text(encoding="utf-8")), tenant_id=ctx.tenant_id)
            return {"report": self.pipeline.ingest(ctx, envelopes).as_dict(), "stats": stats}
        if kind == "billing":
            envelopes, rejected, stats = billing.map_charges(path.read_text(encoding="utf-8"), tenant_id=ctx.tenant_id)
            report = self.pipeline.ingest(ctx, envelopes)
            for item in rejected:
                self.pipeline._quarantine(ctx, billing.SOURCE, "validate", "charge_invalid", f"{item['charge']}: {item['reason']}", report)
            return {"report": report.as_dict(), "stats": stats, "rejected": rejected}
        if kind == "otel":
            envelopes, stats = otel.map_spans(json.loads(path.read_text(encoding="utf-8")), tenant_id=ctx.tenant_id)
            return {"report": self.pipeline.ingest(ctx, envelopes).as_dict(), "stats": stats}
        if kind == "metrics":
            doc = json.loads(path.read_text(encoding="utf-8"))
            return {"stats": metrics.load_metrics_doc(self.db, doc, tenant_id=ctx.tenant_id, received_at=self.clock.now(),
                                                      resolve=lambda ref: Ref.model_validate(ref).resource_id(ctx.tenant_id))}
        raise ValueError(f"unknown step kind {kind!r}")
