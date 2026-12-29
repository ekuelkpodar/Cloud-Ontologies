"""Read-only collection contract shared by every provider (brief §6.1).

A Transport returns pages for one native kind. The Collector handles pagination, throttling
with bounded backoff, access-denied, unsupported kinds, partial results and cursor restart,
and records source coverage. A missing record in a failed or partial scan never means deletion:
only a scan that completed for a kind may reconcile deletions for that kind.

RecordedTransport replays fixtures. Live read-only transports are in `live.py`; they are constructed only by an
operator's explicit, opted-in command and are otherwise never instantiated outside tests with fake senders.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ..ingestion.pipeline import IngestContext, IngestReport, Pipeline
from .mapping import MappingPack


@dataclass
class Page:
    records: list[dict] = field(default_factory=list)
    next_cursor: str | None = None
    status: str = "ok"  # ok | throttled | access_denied | unsupported | error
    detail: str | None = None
    retry_after_s: float | None = None  # what a throttling source asked for, already capped by the transport


class Transport(Protocol):
    read_only: bool

    def fetch(self, native_kind: str, cursor: str | None) -> Page: ...


class RecordedTransport:
    """Replays a recorded, synthetic provider interaction, including failures."""
    read_only = True

    def __init__(self, recording: dict):
        self.recording = recording
        self.calls: list[tuple[str, str | None]] = []
        self._throttle_served: set[tuple[str, str | None]] = set()

    @classmethod
    def from_file(cls, path: str | Path) -> RecordedTransport:
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def fetch(self, native_kind: str, cursor: str | None) -> Page:
        self.calls.append((native_kind, cursor))
        kind = self.recording["kinds"].get(native_kind)
        if kind is None:
            return Page(status="unsupported", detail="kind not available from this source")
        pages = kind["pages"]
        index = 0 if cursor is None else next((i for i, p in enumerate(pages) if p.get("cursor") == cursor), None)
        if index is None:
            return Page(status="error", detail="unknown cursor")
        page = pages[index]
        if page.get("throttle") and (native_kind, cursor) not in self._throttle_served:
            self._throttle_served.add((native_kind, cursor))
            return Page(status="throttled", detail="ThrottlingException (recorded)")
        if page.get("error"):
            return Page(status="access_denied" if "denied" in page["error"].lower() else "error", detail=page["error"])
        return Page(records=page.get("records", []), next_cursor=page.get("next"))


@dataclass
class CollectResult:
    report: IngestReport
    coverage: dict[str, str]
    requests: int = 0
    backoffs: list[float] = field(default_factory=list)
    tombstoned: int = 0


class Collector:
    def __init__(self, pipeline: Pipeline, pack: MappingPack, transport: Transport, *, sleep=lambda seconds: None,
                 max_retries: int = 4, base_backoff: float = 0.5, max_pages: int = 1000):
        if not getattr(transport, "read_only", False):
            raise ValueError("collectors accept read-only transports only")
        self.pipeline, self.pack, self.transport = pipeline, pack, transport
        self.sleep, self.max_retries, self.base_backoff, self.max_pages = sleep, max_retries, base_backoff, max_pages

    def collect(self, ctx: IngestContext, *, scope: str, kinds: list[str], scan_id: str, observed_at: str,
                resume: bool = False, stop_after_pages: int | None = None) -> CollectResult:
        result = CollectResult(IngestReport(), {})
        pages_total = 0
        for kind in kinds:
            started = self.pipeline.clock.now()
            cursor = None
            seen: set[str] = set()
            records = 0
            if resume:
                row = self.pipeline.db.one(
                    "SELECT cursor, status FROM source_coverage WHERE tenant_id = ? AND source = ? AND scope = ? AND native_kind = ?",
                    (ctx.tenant_id, self.pack.source, scope, kind))
                if row and row["status"] == "partial" and row["cursor"]:
                    cursor = row["cursor"]
            resumed = cursor is not None
            status, detail, retries = "complete", None, 0
            while True:
                if stop_after_pages is not None and pages_total >= stop_after_pages:
                    status, detail = "partial", "interrupted before the scan finished"
                    break
                page = self.transport.fetch(kind, cursor)
                result.requests += 1
                if page.status == "throttled":
                    if retries >= self.max_retries:
                        status, detail = "partial", "throttled: retry budget exhausted"
                        break
                    delay = max(self.base_backoff * (2 ** retries), page.retry_after_s or 0.0)     # never sooner than the source asked
                    result.backoffs.append(delay)
                    self.sleep(delay)
                    retries += 1
                    continue
                if page.status != "ok":
                    status = page.status if page.status in ("access_denied", "unsupported") else "failed"
                    detail = page.detail
                    break
                retries = 0
                pages_total += 1
                envelopes = []
                for record in page.records:
                    try:
                        mapped = self.pack.map(record, tenant_id=ctx.tenant_id, source_scope=scope, default_observed_at=observed_at)
                    except (ValueError, KeyError) as exc:
                        self.pipeline._quarantine(ctx, self.pack.source, "normalize", "unmappable_record", str(exc), result.report)
                        continue
                    envelopes += mapped
                    subject = mapped[-1]
                    from ..ingestion.envelope import Envelope
                    seen.add(Envelope.model_validate(subject).subject_ref().resource_id(ctx.tenant_id))
                    records += 1
                result.report.merge(self.pipeline.ingest(ctx, envelopes))
                cursor = page.next_cursor
                if cursor is None:
                    break
                if pages_total >= self.max_pages:
                    status, detail = "partial", "page limit reached"
                    break
            # A resumed scan did not see the first pages: it may not reconcile deletions.
            reconcile = status == "complete" and not resumed
            result.tombstoned += self.pipeline.record_scan(
                ctx, source=self.pack.source, scope=scope, native_kind=kind, scan_id=scan_id, status=status,
                started_at=started, records=records, seen_resource_ids=seen if reconcile else None,
                cursor=cursor if status == "partial" else None, detail=detail, observed_at=observed_at)
            result.coverage[kind] = status
        return result
