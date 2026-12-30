-- Kept failure scenarios (enterprise brief W08): one row per simulation a person chose to keep, with the scenario
-- and where its model came from. A row is a conditional what-if on a model. It is not a forecast of an outage,
-- nothing was injected anywhere to produce it, and it authorizes nothing.
CREATE TABLE cascade_simulations (
  tenant_id TEXT NOT NULL,
  simulation_id TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  recorded_by TEXT NOT NULL,
  model_from TEXT NOT NULL,          -- request | graph
  request_digest TEXT NOT NULL,      -- over the model, scenario, seeds, interventions and options as run
  document TEXT NOT NULL,            -- JSON: the request as run and the answer
  PRIMARY KEY (tenant_id, simulation_id)
);
CREATE INDEX cascade_simulations_recent ON cascade_simulations (tenant_id, recorded_at);
