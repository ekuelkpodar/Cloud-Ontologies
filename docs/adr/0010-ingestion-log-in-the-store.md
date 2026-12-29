# ADR 0010 — The durable ingestion log lives in the store; a broker is an adapter for later

Status: accepted, 2026-12-29.

## Context

The enterprise brief (W02) asks for a durable, bounded, replayable ingestion pipeline and for one primary
durable implementation chosen by an ADR, not several brokers. The candidates were Kafka, NATS JetStream and a
log table in the store the platform already needs (SQLite locally, PostgreSQL in production).

## Decision

The primary implementation is a log in the store: `ingest_log`, `ingest_offsets`, `ingest_failures`
(migration 0007, `aci/ingestion/bus.py`).

Reasons:

- The offline profile must run with no service besides the application. A broker would break that or need a
  second, different implementation for it.
- With the log and the assertion store in one database, applying a record and advancing the consumer's offset
  is one transaction. That gives the one guarantee a broker cannot give by itself: a restart neither repeats
  nor skips a record in the materialized store. With a broker the same path is at-least-once plus the
  pipeline's idempotency, which the pipeline already has.
- No throughput figure exists yet that a table cannot meet. Choosing a broker before measuring would be a
  guess with an operational cost.

## What is promised, and what is not

Promised and tested: durable once `publish` returns; duplicate publishes collapse; in-order, at-least-once
delivery to named consumers; exactly-one materialization by the built-in consumer; back-pressure at a bound
set by the slowest consumer; records that keep failing are set aside with a reason and can be replayed;
late records keep their event time; per-tenant health that reveals nothing about another tenant.

Not promised: exactly-once delivery to consumers outside the store; ordering by event time; throughput beyond
what one database connection gives; fan-out to many consumer groups at scale. No load figure is claimed: none
has been measured yet (W14).

## When to revisit

When a measured ingestion rate exceeds what the store sustains, or when consumers outside the platform need
the stream. The `IngestLog` methods (`publish`, `poll`, `ack`, `fail`, `rewind`, `health`, `trim`) are the
interface a broker adapter would implement; the materializer would then rely on idempotency alone.
