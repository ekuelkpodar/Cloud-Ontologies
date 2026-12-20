-- UCIO event and assertion store. Portable SQL: {{PK}} is replaced per dialect.
-- The store owns instance history. Everything else (RDF, graph read model, Neo4j) is a projection.

CREATE TABLE events (
  seq {{PK}},
  tenant_id TEXT NOT NULL,
  source TEXT NOT NULL,
  event_id TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  operation TEXT NOT NULL,
  observed_at TEXT NOT NULL,
  received_at TEXT NOT NULL,
  correlation_id TEXT,
  causation_id TEXT,
  envelope TEXT NOT NULL,            -- allowlisted + redacted normalized envelope (JSON)
  UNIQUE (tenant_id, source, event_id)
);

CREATE TABLE event_conflicts (
  id {{PK}},
  tenant_id TEXT NOT NULL,
  source TEXT NOT NULL,
  event_id TEXT NOT NULL,
  first_hash TEXT NOT NULL,
  conflicting_hash TEXT NOT NULL,
  received_at TEXT NOT NULL
);

CREATE TABLE quarantine (
  id {{PK}},
  tenant_id TEXT NOT NULL,
  source TEXT NOT NULL,
  stage TEXT NOT NULL,
  reason TEXT NOT NULL,
  diagnostics TEXT NOT NULL,         -- redacted; never the rejected payload itself
  received_at TEXT NOT NULL
);

CREATE TABLE resources (
  resource_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  provider TEXT NOT NULL,
  native_kind TEXT NOT NULL,
  canonical_class TEXT NOT NULL,
  scope TEXT,
  origin TEXT NOT NULL,
  first_seq INTEGER NOT NULL,
  PRIMARY KEY (tenant_id, resource_id)
);

-- Original identifiers live only here ("authorized storage"); projections and exports never read it.
CREATE TABLE native_ids (
  tenant_id TEXT NOT NULL,
  resource_id TEXT NOT NULL,
  native_id TEXT NOT NULL,
  PRIMARY KEY (tenant_id, resource_id)
);

CREATE TABLE identity_decisions (
  id {{PK}},
  tenant_id TEXT NOT NULL,
  decision TEXT NOT NULL,            -- alias | merge | reverse
  subject_id TEXT NOT NULL,
  other_id TEXT,
  alias_kind TEXT,
  alias_hash TEXT,
  reverses INTEGER,
  rationale TEXT NOT NULL,
  actor TEXT NOT NULL,
  valid_from TEXT NOT NULL,
  recorded_at TEXT NOT NULL
);

-- One row per knowledge-version of a claim. Valid time [valid_from, valid_to),
-- knowledge time [recorded_from, recorded_to). NULL upper bound = open.
CREATE TABLE assertions (
  row_id {{PK}},
  assertion_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  kind TEXT NOT NULL,                -- state | relation | dependency | group
  claim_key TEXT NOT NULL,
  subject_id TEXT NOT NULL,
  predicate TEXT NOT NULL,
  object_id TEXT,
  value TEXT NOT NULL,               -- JSON details (attributes, strength, condition, fallback ...)
  valid_from TEXT NOT NULL,
  valid_to TEXT,
  recorded_from TEXT NOT NULL,
  recorded_to TEXT,
  evidence_kind TEXT NOT NULL,       -- observed | declared | inferred | simulated | predicted
  origin TEXT NOT NULL,              -- synthetic | real
  source TEXT NOT NULL,
  event_seq INTEGER NOT NULL,
  confidence REAL
);
CREATE INDEX assertions_claim ON assertions (tenant_id, claim_key);
CREATE INDEX assertions_subject ON assertions (tenant_id, subject_id, predicate);
CREATE INDEX assertions_object ON assertions (tenant_id, object_id, predicate);
CREATE INDEX assertions_aid ON assertions (tenant_id, assertion_id);

CREATE TABLE conflicts (
  id {{PK}},
  tenant_id TEXT NOT NULL,
  claim_key TEXT NOT NULL,
  assertion_a TEXT NOT NULL,
  assertion_b TEXT NOT NULL,
  reason TEXT NOT NULL,
  detected_at TEXT NOT NULL,
  resolution TEXT,
  resolved_by TEXT,
  resolved_at TEXT
);

CREATE TABLE source_coverage (
  tenant_id TEXT NOT NULL,
  source TEXT NOT NULL,
  scope TEXT NOT NULL,
  native_kind TEXT NOT NULL,
  scan_id TEXT NOT NULL,
  status TEXT NOT NULL,              -- complete | partial | failed | access_denied | unsupported | running
  started_at TEXT NOT NULL,
  finished_at TEXT,
  last_complete_at TEXT,
  records INTEGER NOT NULL DEFAULT 0,
  cursor TEXT,
  detail TEXT,
  PRIMARY KEY (tenant_id, source, scope, native_kind)
);

CREATE TABLE unmapped_kinds (
  tenant_id TEXT NOT NULL,
  source TEXT NOT NULL,
  native_kind TEXT NOT NULL,
  seen INTEGER NOT NULL,
  last_seen_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, source, native_kind)
);

-- Transactional outbox: written in the same transaction as events/assertions.
CREATE TABLE outbox (
  seq {{PK}},
  tenant_id TEXT NOT NULL,
  topic TEXT NOT NULL,
  subject TEXT NOT NULL,
  event_seq INTEGER NOT NULL,
  payload TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE projection_checkpoints (
  projection TEXT PRIMARY KEY,
  last_outbox_seq INTEGER NOT NULL,
  updated_at TEXT NOT NULL
);

-- Graph read model (rebuildable projection of currently-known edges).
CREATE TABLE projection_edges (
  tenant_id TEXT NOT NULL,
  row_id INTEGER NOT NULL,
  claim_key TEXT NOT NULL,
  assertion_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  subject_id TEXT NOT NULL,
  predicate TEXT NOT NULL,
  object_id TEXT,
  valid_from TEXT NOT NULL,
  valid_to TEXT,
  evidence_kind TEXT NOT NULL,
  source TEXT NOT NULL,
  PRIMARY KEY (tenant_id, row_id)
);
CREATE INDEX projection_edges_s ON projection_edges (tenant_id, subject_id);
CREATE INDEX projection_edges_o ON projection_edges (tenant_id, object_id);

-- Bulk metrics stay outside the semantic graph.
CREATE TABLE metric_series (
  series_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  resource_id TEXT NOT NULL,
  name TEXT NOT NULL,
  unit TEXT NOT NULL,
  origin TEXT NOT NULL,
  source TEXT NOT NULL,
  PRIMARY KEY (tenant_id, series_id)
);
CREATE TABLE metric_points (
  tenant_id TEXT NOT NULL,
  series_id TEXT NOT NULL,
  ts TEXT NOT NULL,
  value REAL,
  received_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, series_id, ts)
);

CREATE TABLE snapshots (
  snapshot_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  name TEXT,
  as_of TEXT NOT NULL,
  known_at TEXT NOT NULL,
  head_seq INTEGER NOT NULL,
  digest TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, snapshot_id)
);
