-- Kept resource plans (enterprise brief W09): one row per plan or abstention a person chose to keep, with the
-- problem it answered. A row is advice that was given once. It is not a proposal, it approves nothing, and the
-- figures in it are those of the problem as stated, not measurements.
CREATE TABLE resource_plans (
  tenant_id TEXT NOT NULL,
  plan_id TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  recorded_by TEXT NOT NULL,
  status TEXT NOT NULL,              -- plan | abstain
  problem_digest TEXT NOT NULL,      -- over the problem as answered, the model gate included
  model_gate_source TEXT,
  document TEXT NOT NULL,            -- JSON: the problem and the answer
  PRIMARY KEY (tenant_id, plan_id)
);
CREATE INDEX resource_plans_recent ON resource_plans (tenant_id, recorded_at);
