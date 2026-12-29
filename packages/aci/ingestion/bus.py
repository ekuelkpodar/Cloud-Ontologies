"""Durable, bounded, replayable ingestion log (enterprise brief W02; ADR 0010).

Semantics, stated without rounding up:

- `publish` is durable once it returns: the record is committed to the store. Publishing the same
  (tenant, source, event id) again is a no-op that returns the first record's sequence number.
- A consumer reads in sequence order and acknowledges. Delivery is at-least-once: a consumer that stops after
  applying a record and before acknowledging it would see the record again.
- The built-in materializer does not have that window: the log and the assertion store are one database, so it
  applies a record and advances its offset in ONE transaction. A restart cannot apply a record twice or skip one.
  With an external broker that guarantee would become at-least-once plus the pipeline's own idempotency.
- Order is the order of arrival, not of event time. A late record is applied late with its own event time; the
  bitemporal store keeps both times.
- The log is bounded: `publish` refuses when the slowest consumer is more than `max_backlog` records behind.
  Nothing is dropped silently; the producer is told and decides.
- A record that keeps failing is set aside after `max_attempts` with its reason, and the consumer moves on.
  It stays in the log and can be replayed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from ..store.db import Database
from .pipeline import IngestContext, IngestReport, Pipeline

CLASSES = ("inventory", "telemetry", "billing", "security", "deployment")
MAX_PAYLOAD_BYTES = 256 * 1024


class Backpressure(Exception):
    """The log is full for now: the slowest consumer has to catch up before more is accepted."""


class Refused(ValueError):
    """The record cannot be accepted as written."""


@dataclass(frozen=True)
class Record:
    seq: int
    tenant_id: str
    source: str
    event_id: str
    event_time: str | None
    received_at: str
    classification: str
    payload: dict


class IngestLog:
    def __init__(self, db: Database, clock, *, max_backlog: int = 10_000, max_attempts: int = 3, consumers: tuple[str, ...] = ("materializer",)):
        if max_backlog < 1 or max_attempts < 1 or not consumers:
            raise ValueError("max_backlog and max_attempts are at least 1 and at least one consumer is named")
        self.db, self.clock, self.max_backlog, self.max_attempts = db, clock, max_backlog, max_attempts
        for name in consumers:                                   # a consumer exists from the start, so the backlog bound counts it
            self.register(name)

    # ------------------------------------------------------------------ producers
    def register(self, consumer: str) -> None:
        with self.db.transaction():
            if self.db.one("SELECT consumer FROM ingest_offsets WHERE consumer = ?", (consumer,)) is None:
                self.db.insert("ingest_offsets", {"consumer": consumer, "acked_seq": 0, "updated_at": self.clock.now()})

    def publish(self, tenant_id: str, envelope: dict, *, classification: str = "inventory") -> tuple[int, bool]:
        """(sequence number, whether this call added the record). The tenant is the caller's authenticated tenant;
        an envelope that names another one is refused here, before it is stored."""
        if classification not in CLASSES:
            raise Refused(f"classification must be one of {list(CLASSES)}")
        if not isinstance(envelope, dict) or not all(isinstance(envelope.get(k), str) and envelope.get(k) for k in ("event_id", "source", "tenant_id")):
            raise Refused("an envelope names its event_id, source and tenant_id")
        if envelope["tenant_id"] != tenant_id:
            raise Refused("the envelope names another tenant")
        body = json.dumps(envelope, sort_keys=True, separators=(",", ":"))
        if len(body.encode()) > MAX_PAYLOAD_BYTES:
            raise Refused(f"an envelope is at most {MAX_PAYLOAD_BYTES} bytes")
        with self.db.transaction():
            prior = self.db.one("SELECT seq FROM ingest_log WHERE tenant_id = ? AND source = ? AND event_id = ?",
                                (tenant_id, envelope["source"], envelope["event_id"]))
            if prior:
                return int(prior["seq"]), False
            if self.backlog() >= self.max_backlog:
                raise Backpressure(f"{self.max_backlog} records are waiting for the slowest consumer")
            seq = self.db.insert("ingest_log", {"tenant_id": tenant_id, "source": envelope["source"], "event_id": envelope["event_id"],
                                                "event_time": envelope.get("observed_at") if isinstance(envelope.get("observed_at"), str) else None,
                                                "received_at": self.clock.now(), "classification": classification, "payload": body}, pk="seq")
            return int(seq), True

    # ------------------------------------------------------------------ consumers
    def offset(self, consumer: str) -> int:
        row = self.db.one("SELECT acked_seq FROM ingest_offsets WHERE consumer = ?", (consumer,))
        if row is None:
            raise KeyError(f"unknown consumer {consumer!r}")
        return int(row["acked_seq"])

    def poll(self, consumer: str, limit: int = 100) -> list[Record]:
        rows = self.db.query("SELECT * FROM ingest_log WHERE seq > ? ORDER BY seq LIMIT ?", (self.offset(consumer), max(1, min(limit, 1000))))
        return [Record(int(r["seq"]), r["tenant_id"], r["source"], r["event_id"], r["event_time"], r["received_at"], r["classification"],
                       json.loads(r["payload"])) for r in rows]

    def ack(self, consumer: str, seq: int) -> None:
        """Everything up to `seq` is done. An offset never moves backwards here; `rewind` does that on purpose."""
        with self.db.transaction():
            if seq > self.offset(consumer):
                self.db.execute("UPDATE ingest_offsets SET acked_seq = ?, updated_at = ? WHERE consumer = ?", (seq, self.clock.now(), consumer))

    def fail(self, consumer: str, record: Record, reason: str) -> str:
        """Count a failed attempt. Returns "retry" while attempts remain, else "dead": the record is set aside and
        the consumer's offset moves past it."""
        with self.db.transaction():
            row = self.db.one("SELECT attempts FROM ingest_failures WHERE consumer = ? AND seq = ?", (consumer, record.seq))
            attempts = (row["attempts"] if row else 0) + 1
            dead = attempts >= self.max_attempts
            now = self.clock.now()
            if row:
                self.db.execute("UPDATE ingest_failures SET attempts = ?, reason = ?, dead = ?, updated_at = ? WHERE consumer = ? AND seq = ?",
                                (attempts, reason[:500], int(dead), now, consumer, record.seq))
            else:
                self.db.insert("ingest_failures", {"consumer": consumer, "seq": record.seq, "tenant_id": record.tenant_id, "attempts": attempts,
                                                   "reason": reason[:500], "dead": int(dead), "updated_at": now})
            if dead:
                self.ack(consumer, record.seq)
            return "dead" if dead else "retry"

    def rewind(self, consumer: str, seq: int) -> None:
        """Replay from just after `seq` (0 replays everything still retained). Failure counts from there on are cleared."""
        with self.db.transaction():
            self.offset(consumer)
            self.db.execute("UPDATE ingest_offsets SET acked_seq = ?, updated_at = ? WHERE consumer = ?", (max(0, seq), self.clock.now(), consumer))
            self.db.execute("DELETE FROM ingest_failures WHERE consumer = ? AND seq > ?", (consumer, max(0, seq)))

    # ------------------------------------------------------------------ health and retention
    def backlog(self) -> int:
        """Records the slowest consumer has not acknowledged."""
        slowest = self.db.scalar("SELECT MIN(acked_seq) FROM ingest_offsets")
        return int(self.db.scalar("SELECT COUNT(*) FROM ingest_log WHERE seq > ?", (slowest or 0,)) or 0)

    def health(self, consumer: str, tenant_id: str | None = None) -> dict:
        """Lag and failures of one consumer. With a tenant, only that tenant's records are counted, so one tenant's
        view says nothing about another's volume."""
        offset = self.offset(consumer)
        scope, args = ("AND tenant_id = ?", (tenant_id,)) if tenant_id else ("", ())
        waiting = self.db.one(f"SELECT COUNT(*) AS n, MIN(received_at) AS oldest FROM ingest_log WHERE seq > ? {scope}", (offset, *args))
        assert waiting is not None
        failures = self.db.one(f"SELECT COALESCE(SUM(dead), 0) AS dead, COUNT(*) - COALESCE(SUM(dead), 0) AS retrying FROM ingest_failures "
                               f"WHERE consumer = ? {scope}", (consumer, *args))
        assert failures is not None
        return {"consumer": consumer, "waiting": int(waiting["n"]), "oldest_waiting_received_at": waiting["oldest"],
                "set_aside": int(failures["dead"]), "retrying": int(failures["retrying"]),
                "backlog_limit": self.max_backlog, "accepting": self.backlog() < self.max_backlog}

    def set_aside(self, consumer: str, tenant_id: str) -> list[dict]:
        return self.db.query("SELECT f.seq, l.source, l.event_id, f.attempts, f.reason, f.updated_at FROM ingest_failures f JOIN ingest_log l ON l.seq = f.seq "
                             "WHERE f.consumer = ? AND f.tenant_id = ? AND f.dead = 1 ORDER BY f.seq", (consumer, tenant_id))

    def trim(self, keep_last: int = 0) -> int:
        """Delete records every consumer has acknowledged, keeping the newest `keep_last` of them for replay."""
        with self.db.transaction():
            slowest = int(self.db.scalar("SELECT MIN(acked_seq) FROM ingest_offsets") or 0)
            cutoff = slowest - max(0, keep_last)
            if cutoff <= 0:
                return 0
            count = int(self.db.scalar("SELECT COUNT(*) FROM ingest_log WHERE seq <= ?", (cutoff,)) or 0)
            self.db.execute("DELETE FROM ingest_failures WHERE seq <= ?", (cutoff,))
            self.db.execute("DELETE FROM ingest_log WHERE seq <= ?", (cutoff,))
            return count


def materialize(log: IngestLog, pipeline: Pipeline, *, consumer: str = "materializer", limit: int = 100, actor: str = "ingest-log",
                before_ack=None) -> IngestReport:
    """Apply waiting records to the assertion store, in order. Each record and its acknowledgement are one transaction.
    A record whose application raises is counted as a failed attempt and blocks the ones after it until it succeeds
    or is set aside, so order is kept. `before_ack` exists for the tests that stop the process at that point."""
    total = IngestReport()
    for record in log.poll(consumer, limit):
        try:
            with log.db.transaction():
                report = pipeline.ingest(IngestContext(record.tenant_id, actor), [record.payload])
                if before_ack:
                    before_ack(record)
                log.ack(consumer, record.seq)
        except Exception as exc:                                 # noqa: BLE001 — the reason is recorded; the loop decides whether to go on
            if log.fail(consumer, record, f"{type(exc).__name__}: {exc}") == "retry":
                break
            total.quarantined += 1
            total.quarantine_reasons["set_aside_after_retries"] = total.quarantine_reasons.get("set_aside_after_retries", 0) + 1
            continue
        total.merge(report)
    return total
