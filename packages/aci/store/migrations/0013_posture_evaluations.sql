-- Recorded posture evaluations (enterprise brief W11): one row per evaluation a person chose to keep, with every
-- answer and what changed since the one before. A row is a record of rule answers on recorded facts at one time.
-- It is not a compliance statement and it authorizes nothing.
CREATE TABLE posture_evaluations (
  tenant_id TEXT NOT NULL,
  evaluation_id TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  recorded_by TEXT NOT NULL,
  valid_at TEXT NOT NULL,
  known_at TEXT NOT NULL,
  pack_id TEXT NOT NULL,
  pack_version TEXT NOT NULL,
  answers_digest TEXT NOT NULL,      -- over pack, rules, parameters and answers: equal digests mean equal answers
  document TEXT NOT NULL,            -- JSON: rule ids, parameters, totals, answers, change since the previous record
  PRIMARY KEY (tenant_id, evaluation_id)
);
CREATE INDEX posture_evaluations_recent ON posture_evaluations (tenant_id, recorded_at);
