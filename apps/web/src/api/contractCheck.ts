// Compile-time agreement between the hand-written types the views use (types.ts) and the types generated from the
// API's OpenAPI document (generated.ts). Each line fails `tsc` when the client reads a member that the API does not
// declare, or expects a narrower value than the API promises. Only responses with a declared schema can be checked.
import type * as G from "./generated";
import type * as O from "./opsTypes";
import type * as T from "./types";

/** `Declared` (what the API promises) must satisfy `Used` (what the client reads). */
type Satisfies<Declared extends Used, Used> = Declared;

export type Checks = [
  Satisfies<G.Health, T.Health>,
  Satisfies<G.Identity, T.Me>,
  Satisfies<G.Clock, T.TimeInfo>,
  Satisfies<G.Resource, T.Resource>,
  Satisfies<G.Edge, T.Edge>,
  Satisfies<G.Owner, T.Owner>,
  Satisfies<G.ResourceList, Omit<T.ResourcePage, "items">>,
  Satisfies<G.ResourceDetail, Omit<T.ResourceDetail, "dependencies" | "history" | "resource">>,
  Satisfies<G.Neighborhood, T.Neighborhood>,
  Satisfies<G.QuestionAnswer, Omit<T.QuestionAnswer<unknown>, "time_scope">>,
  Satisfies<G.Capabilities, T.Capabilities>,
  Satisfies<G.Drift, T.Drift>,
  Satisfies<G.Impact, T.Impact>,
  Satisfies<G.GraphPath, T.GraphPath>,
  Satisfies<G.Integrations, T.Integrations>,
  Satisfies<G.Mappings, { mapper_coverage: T.MapperCoverage[] }>,
  Satisfies<G.Modules, T.Modules>,
  Satisfies<G.Diff, Omit<T.Diff, "changes">>,
  Satisfies<G.ValidationReport, T.ValidationReport>,
  Satisfies<G.Conflict, T.Conflict>,
  Satisfies<G.EvidenceBundle, T.EvidenceBundle>,
  Satisfies<G.Term, Omit<T.Term, "constraints">>,
  Satisfies<G.TermPage, Omit<T.Page<unknown>, "next_offset">>,
  Satisfies<G.Snapshot, O.Snapshot>,
  Satisfies<G.SnapshotPage["items"][number], O.Snapshot>,
  Satisfies<G.ScenarioPage["items"][number], O.ScenarioRow>,
  Satisfies<G.ExperimentList["items"][number], O.JobRow>,
  Satisfies<G.ProposalList["items"][number], O.ProposalRow>,
  Satisfies<G.ExperimentReplay, O.Replay>,
  Satisfies<G.GovernanceSettings, O.GovSettings>,
  Satisfies<G.SimulatedTarget, O.SimTarget>,
  Satisfies<G.Scenario, O.Scenario>,
  Satisfies<G.Experiment, O.Job>,
  Satisfies<G.Proposal, O.Proposal>,
  Satisfies<G.Decision, O.Decision>,
  Satisfies<G.Governance, O.Governance>,
  Satisfies<G.Forecast, O.Forecast>,
  Satisfies<G.TwinReference, O.TwinReference>,
  Satisfies<G.ForecastEvaluation, O.ForecastEvaluation>,
  Satisfies<G.Explanation, O.ReplicaExplanation>,
  Satisfies<G.RunResult, O.RunResult>,
  Satisfies<G.PlanResult, O.PlanResult>,
  Satisfies<NonNullable<G.Experiment["manifest"]>, NonNullable<O.Job["manifest"]>>,
  Satisfies<G.BenchmarkResult, O.BenchmarkResult>,
  Satisfies<G.CQ5Answer[number], T.CacheAnswer>,
  Satisfies<G.CQ8Answer, T.FreshnessAnswer>,
];
