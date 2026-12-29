-- Durable ingestion log (enterprise brief W02). Producers append; a named consumer reads in order and records how far
-- it got. The log lives in the same store as the assertions, so applying a record and advancing the consumer's offset
-- is one transaction. It is not the history of record: the events table is. Rows here are deleted once every consumer
-- has passed them and the retention allows.
CREATE TABLE ingest_log (
  seq {{PK}},
  tenant_id TEXT NOT NULL,
  source TEXT NOT NULL,
  event_id TEXT NOT NULL,
  event_time TEXT,                   -- when the source says it happened; may be older than rows before it
  received_at TEXT NOT NULL,
  classification TEXT NOT NULL,      -- payload class named by the producer: inventory | telemetry | billing | security | deployment
  payload TEXT NOT NULL,             -- the envelope as JSON, after the producer's redaction
  UNIQUE (tenant_id, source, event_id)
);
CREATE TABLE ingest_offsets (
  consumer TEXT PRIMARY KEY,
  acked_seq BIGINT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE ingest_failures (
  consumer TEXT NOT NULL,
  seq BIGINT NOT NULL,
  tenant_id TEXT NOT NULL,
  attempts INTEGER NOT NULL,
  reason TEXT NOT NULL,
  dead INTEGER NOT NULL,             -- 1 once the attempts are used up: set aside, the consumer moves on
  updated_at TEXT NOT NULL,
  PRIMARY KEY (consumer, seq)
);
