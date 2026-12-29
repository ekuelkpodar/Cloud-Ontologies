// Twin, simulation and governance shapes (phase 2), as observed from the running API at 8459b7b.
import type { Json, QuestionAnswer } from "./types";

export interface Snapshot { snapshot_id: string; name: string | null; as_of: string; known_at: string; head_seq: number; digest: string; created_at: string }

export interface GraphInput { value: unknown; what: string; evidence: string[] }
export interface ConnectionBudget {
  limit: number; reserved: number; available: number; api_pool: number; worker_pools: number | null; api_pods: number; used: number;
  max_api_pods_api_only: number; max_api_pods: number | null; within_budget: boolean; explanation: string[];
}
export interface TwinConfig {
  model_version: string;
  calibration: { status: string; evidence: string; valid_arrival_rate_rps: number[]; valid_api_pods: number[] };
  slo: { accept_p95_ms: number; confirmation_queue_age_s: number; max_time_outside_fraction: number };
  api: { ready_pods: number } & Json;
  price_table: { version: string; currency: string; api_pod_hour: number };
  [section: string]: unknown;
}
export interface Intervention { kind: string; at_s: number; factor?: number; value?: number }
export interface Scenario {
  scenario_id: string; name: string; snapshot: Snapshot; parent_id: string | null; overrides: Json;
  effective_overrides: Record<string, { value: unknown; set_in: string }>; interventions: Intervention[]; config: TwinConfig;
  config_digest: string; model_version: string; graph_inputs: Record<string, GraphInput>; missing_graph_inputs: unknown[];
  target: { deployment_id: string; resource_version: string; generation: number; spec_replicas: number; ready_replicas: number; managed_by: unknown[] } | null;
  assumptions: string; connection_budget: ConnectionBudget; created_by: string; created_at: string; writes_observed_state: boolean;
}
export interface ScenarioRow { scenario_id: string; name: string; snapshot_id: string; parent_id: string | null; config_digest: string; created_by: string; created_at: string }
export interface TwinReference {
  model_version: string; config: TwinConfig; config_digest: string;
  editable: Record<string, { type: string; minimum: number; maximum: number }>; editable_enums: Record<string, string[]>;
  editable_notes?: Record<string, string>;
  interventions: string[]; calibration: TwinConfig["calibration"]; data_label: string;
}

export interface Forecast {
  status: string; reason?: string; model?: string; model_revision?: string; horizon_s?: number; label?: string;
  interval?: { nominal: number; basis: string; available: boolean };
  points: { offset_s: number; point: number; low: number; high: number }[];
  vintage?: { created_at: string; last_observation_at: string; series_id: string; unit: string; origin: string };
  recent_observations?: { step_s: number; ends_at: string; values: number[] };
  note?: string;
}
export interface ForecastScore { wape: number | null; defined?: boolean; mae: number | null; bias: number | null; n: number }
export interface ForecastEvaluation {
  status?: string; reason?: string; model_revision?: string; points?: number; step_s?: number; period_steps?: number; missing_points?: number;
  windows?: Record<string, [number, number]>; note?: string; origin?: string; series_id?: string;
  horizons?: { horizon_s: number; selected: string | null; selected_on?: string; strongest_on_test?: string | null; label?: string;
    models: { model: string; validation?: ForecastScore; test?: ForecastScore; interval?: { nominal: number; test_coverage: number | null; n?: number } }[] }[];
  tree_model?: { model?: string; trained: boolean; status?: string; reason?: string };
}

export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "canceled" | "timed_out";
/** Reported by benchmark (simulation runs) and plan-comparison (candidates) jobs; null for a single run or before the first step. */
export interface JobProgress { done: number; total: number; unit: string }
export interface Job<R = unknown> {
  experiment_id: string; scenario_id: string; kind: "run" | "benchmark" | "plan-comparison"; status: JobStatus; request: Json;
  result: R | null; manifest: { result_digest?: string; config_digest?: string } | null; error: unknown;
  created_by: string; created_at: string; started_at: string | null; finished_at: string | null; limitations: string[];
  progress?: JobProgress | null;
}
export interface JobRow { experiment_id: string; scenario_id: string; kind: Job["kind"]; status: JobStatus; created_by: string; created_at: string; finished_at: string | null }

export interface RunSummary {
  p50_ms: number | null; p95_ms: number | null; p99_ms: number | null; failed_request_fraction: number; time_outside_slo_s: number;
  max_confirmation_queue_age_s: number; time_to_recover_s: number | null; capacity_seconds: number; modeled_cost: number | null; scale_events: number;
  accept_slo_met: boolean; confirmation_slo_met: boolean;
}
export interface SeriesPoint {
  t: number; arrival_rps: number; p95_ms: number | null; queue: number; ready_pods: number; desired_pods: number;
  confirmation_age_s: number; db_in_use: number;
}
export interface RunResult {
  summary: RunSummary; series?: SeriesPoint[]; scale_log: Json[]; controller: Json; limitations: string[]; outside_calibrated_range: unknown[];
  data_label: string; seed: number; duration_s: number; warmup_s: number; bucket_s: number; config_digest: string;
  metrics: { modeled_cost: { amount: number | null; currency: string | null; kind: string; price_table_version: string | null; reason?: string }; measured_window_s: number };
  dependencies?: {
    state_seconds: { available: number; degraded: number; unavailable: number }; unknown_seconds: number; definitions: Record<string, string>;
    database: { members: number; write_quorum: number; members_up_at_end: number; standby: boolean; failover_time_s: number };
    failovers: { at_s: number; standby: boolean; restored_at_s: number | null; outage_s: number; restored_within_run: boolean; failed_requests_during: number }[];
  };
}
export interface Stat { mean: number | null; min: number | null; max: number | null; n: number }
export interface BenchmarkArm {
  controller: string; runs: number; meets_all_objectives: boolean; accept_slo_met_runs: number; confirmation_slo_met_runs: number;
  capacity_seconds: Stat; p95_ms: Stat; failed_request_fraction: Stat; time_outside_slo_s: Stat; modeled_cost: Stat; scale_events: Stat;
  max_confirmation_queue_age_s: Stat;
}
export interface Paired { mean: number | null; ci95: [number, number] | null; n: number; method?: string; note?: string }
export interface BenchmarkResult {
  summary: BenchmarkArm[]; paired_differences: Record<string, Record<string, Record<string, Paired>>>; baselines: Record<string, string>;
  finding: string; cheapest_feasible: string | null; controllers: Record<string, Json>; notes: string[]; seeds: number[];
  price_table: { currency: string; version: string; api_pod_hour: number } | null;
  timelines: Record<string, TimelinePoint[]>; timeline_note: string;
  refusals: Record<string, { arrivals_per_run: number; reasons: Record<string, { label: string; mean_per_run: number; share_of_arrivals: number | null }> }>;
}
export interface Spread { mean: number; min: number; max: number }
export interface TimelinePoint { t: number; seeds: number; p95_ms: Spread | null; confirmation_queue: Spread | null; ready_pods: Spread | null; arrival_rps: Spread | null }
export interface Reason { gate: string; detail: string; arithmetic?: string[] }
export interface CandidateMetrics {
  capacity_seconds: number; modeled_cost: number | null; nominal_p95_ms: number | null; worst_p95_ms: number | null;
  worst_failed_request_fraction: number; worst_confirmation_queue_age_s: number; runs: number; scenarios_completed: number;
}
export interface Candidate {
  candidate: string; status: "feasible" | "rejected" | (string & {}); reasons: Reason[]; metrics?: CandidateMetrics; cost?: number; rank?: number;
  pareto_efficient?: boolean; executable_as_proposal: boolean; is_no_op: boolean; note?: string; replicas?: number; evaluated?: boolean;
}
export interface PlanResult {
  decision: "recommend" | "no-action" | "infeasible" | (string & {});
  recommendation: { candidate: string; target_replicas: number; first_step: { from: number; to: number; operation?: string } | null; why: string; note?: string; steps_required?: number; cost?: number } | null;
  candidates: Candidate[]; rejected: { candidate: string; reasons: Reason[] }[]; pareto_frontier: string[];
  sensitivity: Record<string, { best: string | null; changes_recommendation: boolean; weights: Record<string, number> }>;
  no_action_baseline: { candidate: string; meets_objectives: boolean; metrics?: CandidateMetrics; reasons: Reason[]; status: string } | null;
  infeasibility_report?: unknown; weights: Record<string, number>; weight_units: Record<string, string>; hard_gates: string[]; notes: string[];
  current_replicas: number; bounds: { minimum: number; maximum: number; maximum_step: number }; seeds: number[]; uncertainty_scenarios: string[];
  data_label: string; feasible: string[];
}
export interface Replay { experiment_id: string; stored_result_digest: string; replayed_result_digest: string; matches: boolean; tolerance: string }

export interface ReplicaExplanation {
  facts: { question: string; answer: string[]; bound: number | null; bound_kind: string; within_budget: boolean; sources: Record<string, GraphInput> }[];
  evidence: string[]; limitations: string[];
}

export interface SimTarget {
  target_uid: string; cluster_scope: string; namespace: string; replicas: number; resource_version: number; generation: number;
  controllers: string[]; last_action_at: string | null; last_change_id: string | null; fault: Json | null; seeded_from: string; kind: string;
}
export interface GovSettings { mode: string; kill_switch: boolean; updated_by: string; updated_at: string | null; permits: string; is_default: boolean }
export interface Governance {
  settings: GovSettings; modes: { mode: string; permits: string }[];
  policy: { policy_version: string; allowed_operations: string[]; required_approvals: number; proposal_ttl_seconds: number; cooldown_seconds: number;
    max_actions_per_hour: number; max_snapshot_age_seconds: number; max_metric_age_seconds: number; lab_profile_enabled: boolean } | null;
  policy_engine: string; executor: string; executor_calls: number; simulated_targets: SimTarget[]; production_execution: string;
}
export interface Plan {
  from: number; to: number; operation: string; bounds: { minimum: number; maximum: number; maximum_step: number }; expected_version: string;
  expires_at: string; issued_at: string; policy_version: string; mode: string; target_uid: string; scenario_id: string; experiment_id: string;
  snapshot_id: string; verification: { p95_limit_ms: number; window_seconds: number }; compensation: { operation: string; to: number };
}
export interface CodeReason { code: string; detail: string }
export interface Proposal {
  proposal_id: string; state: string; terminal: boolean; plan: Plan; digest: string; created_by: string; actor_kind: string; created_at: string;
  reasons: CodeReason[]; verification: Json | null; decision_id: string; automatic_dispatch: boolean; executor: string;
  model_basis?: { model_id: string | null; model_state: string; supports_change_outside_simulation: boolean; reasons: string[] } | null;
}
export interface ProposalRow { proposal_id: string; state: string; created_by: string; created_at: string; from: number; to: number; mode: string }
export interface Decision {
  decision_id: string; proposal_id: string; state: string; plan: Plan; digest: string; digest_valid: boolean;
  timeline: { seq: number; from_state: string | null; to_state: string; actor: string; at: string; detail: Json }[];
  policy_decisions: { seq: number; step: string; engine: string; policy_version: string; decision: string; reasons: CodeReason[]; at: string }[];
  approvals: { approver: string; decision: string; digest: string; at: string }[];
  executions: { step: string; status: string; idempotency_key: string; before_state: SimTarget | null; after_state: SimTarget | null; at: string }[];
  verification: Json | null; why_denied: unknown[]; fresh_approval_required_if: string[]; reproduce: Record<string, string>;
}
export type AnyQuestion = QuestionAnswer<unknown>;
