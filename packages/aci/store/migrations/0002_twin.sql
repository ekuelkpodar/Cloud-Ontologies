-- Scenarios, experiments and jobs. Scenarios are immutable copy-on-write forks of a snapshot:
-- they hold only overrides and never touch events or assertions.

CREATE TABLE scenarios (
  scenario_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  name TEXT NOT NULL,
  snapshot_id TEXT NOT NULL,
  parent_id TEXT,
  overrides TEXT NOT NULL,           -- JSON: only the parameters that differ from the parent
  interventions TEXT NOT NULL,       -- JSON list
  config_digest TEXT NOT NULL,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, scenario_id)
);

CREATE TABLE experiments (
  experiment_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  scenario_id TEXT NOT NULL,
  kind TEXT NOT NULL,                -- run | benchmark | plan-comparison
  status TEXT NOT NULL,              -- queued | running | succeeded | failed | canceled | timed_out
  request TEXT NOT NULL,             -- JSON, exactly what was asked
  result TEXT,                       -- JSON metrics and series
  manifest TEXT,                     -- JSON reproducibility manifest
  error TEXT,
  cancel_requested INTEGER NOT NULL DEFAULT 0,
  idempotency_key TEXT,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT,
  PRIMARY KEY (tenant_id, experiment_id)
);
CREATE INDEX experiments_idem ON experiments (tenant_id, idempotency_key);
