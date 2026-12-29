-- Registry of calibrated twin models (enterprise brief W04). A row is one calibration run: its parameters with their
-- confidence, where the data came from, how it was split, how validation went and for which loads it may be used.
-- The document is immutable; only the state and the held-out evaluation are added later.
CREATE TABLE twin_models (
  tenant_id TEXT NOT NULL,
  model_id TEXT NOT NULL,
  state TEXT NOT NULL,               -- uncalibrated | calibrated | validated | degraded | unsupported
  data_origin TEXT NOT NULL,         -- generated | measured, as declared by the dataset
  dataset_digest TEXT NOT NULL,
  created_at TEXT NOT NULL,
  created_by TEXT NOT NULL,
  document TEXT NOT NULL,            -- JSON: the calibration report
  heldout TEXT,                      -- JSON: the held-out evaluation, once run
  PRIMARY KEY (tenant_id, model_id)
);
