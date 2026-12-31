// GENERATED from packages/contracts/openapi.json by `make docs`. Do not edit: CI fails on drift.
// Request bodies, the problem document and the success responses that declare a schema. An operation that is
// not in SuccessResponse declares no success schema yet; its shape is hand-written in types.ts.

export interface AliasLookup {
  alias_kind: string;
  alias: string;
  valid_at?: string | null;
  known_at?: string | null;
}

export interface AliasLookupResult {
  alias_kind: string;
  time_scope: {
    /** UTC timestamp, microsecond precision */
    valid_at: string;
    /** UTC timestamp, microsecond precision */
    known_at: string;
  };
  candidates: unknown[];
  distinct_resources: number;
  ambiguous: boolean;
  withdrawn_decisions: number;
  note: string;
}

export interface AssertionDetail {
  assertion_id: string;
  kind: string;
  predicate: string;
  subject: string;
  subject_label: string;
  object: string | null;
  object_label: string | null;
  evidence_kind: string;
  origin: string;
  source: string;
  confidence: number | null;
  details: Record<string, unknown> | null;
  versions: ({
    /** UTC timestamp, microsecond precision */
    valid_from: string;
    valid_to: string | null;
    /** UTC timestamp, microsecond precision */
    recorded_from: string;
    recorded_to: string | null;
  })[];
  evidence: Record<string, unknown> | null;
  claim_lineage: unknown[];
  conflicts: unknown[];
  derivation: unknown;
  explanation: unknown[];
}

/** The result of recomputing the hash chain over the caller's governance audit trail. Tamper-evidence, not tamper-prevention. */
export interface AuditIntegrity {
  rows: number;
  chained_rows: number;
  rows_without_a_hash: number;
  intact: boolean;
  first_break: Record<string, unknown> | null;
  method: string;
  limits: string[];
  /** The newest chained row and its hash; null when no row is chained. Keep it outside this service to use as a checkpoint. */
  head: Record<string, unknown> | null;
  /** Whether the row named in the request still has the hash given; null when none was given. */
  checkpoint: Record<string, unknown> | null;
}

/** A list returned whole. */
export interface AuditTrail {
  items: ({
    id: number;
    /** UTC timestamp, microsecond precision */
    at: string;
    actor: string;
    actor_kind: string;
    action: string;
    outcome: string;
    code: string | null;
    subject: string | null;
    detail: Record<string, unknown>;
  })[];
}

/** The enterprise benchmark report committed with the code. Recorded, not live; every measured value is synthetic. */
export interface BenchmarkReport {
  available: boolean;
  reason: string | null;
  schema: string;
  recorded_not_live: true;
  regenerate_with: string;
  environment: Record<string, unknown> | null;
  summary: Record<string, unknown> | null;
  notes: string[];
  results: ({
    id: string;
    workstream: string;
    metric: string;
    status: "measured" | "NOT EVALUATED" | "blocked";
    classification: "synthetic" | "lab" | "production" | "none";
    value: number | null;
    unit: string;
    target: string | null;
    verdict: string;
    scope: string;
    uncertainty: string;
    source: string;
    needed: string | null;
    /** 95% Wilson interval where the value is a proportion of generated cases */
    interval_95: number[] | null;
  })[];
}

/** Every controller on the same workload and seeds. Differences are properties of the model, not measured savings. */
export interface BenchmarkResult {
  kind: "benchmark";
  seeds: number[];
  controllers: Record<string, Record<string, unknown>>;
  summary: ({
    controller: string;
    runs: number;
    meets_all_objectives: boolean;
    accept_slo_met_runs: number;
    confirmation_slo_met_runs: number;
    /** over the seeds that have a value; mean, min and max are null when none has */
    capacity_seconds: {
      mean: number | null;
      min: number | null;
      max: number | null;
      n: number;
    };
    /** over the seeds that have a value; mean, min and max are null when none has */
    p95_ms: {
      mean: number | null;
      min: number | null;
      max: number | null;
      n: number;
    };
    /** over the seeds that have a value; mean, min and max are null when none has */
    failed_request_fraction: {
      mean: number | null;
      min: number | null;
      max: number | null;
      n: number;
    };
    /** over the seeds that have a value; mean, min and max are null when none has */
    time_outside_slo_s: {
      mean: number | null;
      min: number | null;
      max: number | null;
      n: number;
    };
    /** over the seeds that have a value; mean, min and max are null when none has */
    modeled_cost: {
      mean: number | null;
      min: number | null;
      max: number | null;
      n: number;
    };
    /** over the seeds that have a value; mean, min and max are null when none has */
    scale_events: {
      mean: number | null;
      min: number | null;
      max: number | null;
      n: number;
    };
    /** over the seeds that have a value; mean, min and max are null when none has */
    max_confirmation_queue_age_s: {
      mean: number | null;
      min: number | null;
      max: number | null;
      n: number;
    };
  })[];
  runs: Record<string, ({
    seed: number;
    accept_slo_met: boolean;
    confirmation_slo_met: boolean;
  })[]>;
  paired_differences: Record<string, Record<string, Record<string, {
    mean: number | null;
    ci95: null | [number, number];
    n: number;
    method?: string;
    note?: string;
  }>>>;
  timelines: Record<string, ({
    t: number;
    seeds: number;
    p95_ms: null | {
      mean: number;
      min: number;
      max: number;
    };
    confirmation_queue: null | {
      mean: number;
      min: number;
      max: number;
    };
    ready_pods: null | {
      mean: number;
      min: number;
      max: number;
    };
    arrival_rps: null | {
      mean: number;
      min: number;
      max: number;
    };
  })[]>;
  timeline_note: string;
  refusals: Record<string, {
    arrivals_per_run: number;
    reasons: Record<string, {
      label: string;
      mean_per_run: number;
      share_of_arrivals: number | null;
    }>;
  }>;
  baselines: Record<string, string>;
  finding: string;
  cheapest_feasible: string | null;
  price_table: null | {
    currency: string;
    version: string;
    api_pod_hour: number;
  };
  notes: string[];
}

export interface Bounds {
  minimum: number;
  maximum: number;
  maximum_step: number;
}

export type CQ10Answer = ({
  product: string;
  comparable_to: string;
  assumptions: unknown[];
  other_assumptions: unknown[];
})[];

export interface CQ11Answer {
  service: string;
  allocated_once: unknown[];
  shared_not_allocated: unknown[];
  unallocated: unknown[];
  totals_by_currency: {
    allocated_to_service: Record<string, unknown>;
    shared_not_allocated: Record<string, unknown>;
    unallocated: Record<string, unknown>;
  };
}

export interface CQ12Answer {
  max_age_days: number;
  targets: unknown[];
  restore_tested: unknown[];
}

export interface CQ13Answer {
  assessments: unknown[];
  requirements_awaiting_review: unknown[];
}

export interface CQ14Answer {
  ready_pods: number;
  burst_rps: number;
  burst_seconds: number;
  seed: number;
  estimate: {
    no_burst: Record<string, unknown>;
    burst: Record<string, unknown>;
  };
  graph_inputs: {
    "api.ready_pods": number;
    "workers.count": number;
    "api.pool_size_per_pod": number;
    "workers.pool_size_per_pod": number;
    "database.connection_limit": number;
    "database.reserved_connections": number;
    "slo.accept_p95_ms": number;
    "slo.confirmation_queue_age_s": number;
    "api.min_replicas": number;
    "api.max_replicas": number;
    "api.max_step": number;
  };
  missing_graph_inputs: unknown[];
  data_label: string;
}

export interface CQ15Answer {
  decision: string;
  recommendation: null | {
    candidate: string;
    cost: number;
    first_step: Record<string, unknown> | null;
    note: string;
    steps_required: number;
    target_replicas: number;
    why: string;
  };
  feasible: unknown[];
  rejected: unknown[];
  pareto_frontier: unknown[];
  uncertainty_scenarios: unknown[];
  hard_gates: unknown[];
  no_action_baseline: {
    candidate: string;
    meets_objectives: boolean;
    metrics: Record<string, unknown>;
    reasons: unknown[];
    status: string;
  };
  seeds: unknown[];
  data_label: string;
  scenario_id: string;
}

export interface CQ16Answer {
  decision_id: string;
  state: string;
  why_denied: ({
    code: string;
    detail: string;
  })[];
  policy_version: string;
  policy_versions_evaluated: string[];
  failed_closed: boolean;
  fresh_approval_required_if: string[];
  approvals: ({
    approver: string;
    decision: string;
    bound_to_digest: string;
  })[];
}

export interface CQ17Answer {
  decision_id: string;
  state: string;
  checks: {
    plan_digest_matches: boolean;
    snapshot_available: boolean;
    observation_recomputed: boolean;
    simulation_replay_matches: boolean;
    authorization_recorded: boolean;
    policy_inputs_recorded: boolean;
    verification_recorded: boolean;
  };
  reproducible: boolean;
  simulation_result_digest: string;
  verification: {
    baseline_p95_ms_before_change: number;
    data_label: string;
    demand_point_at: string;
    demand_rps: number;
    failed_request_fraction: number;
    injected_fault: unknown;
    max_confirmation_queue_age_s: number;
    p95_limit_ms: number;
    p95_ms: number;
    passed: boolean;
    replicas: number;
    seed: number;
    status: string;
    window_seconds: number;
  };
  forecast: string;
}

export interface CQ1Answer {
  count: number;
  by_provider: Record<string, number>;
  virtual_machines: unknown[];
}

export interface CQ2Answer {
  service: string;
  capabilities: unknown[];
  owner_status: string;
  owner: string | null;
  owner_effective_from: string | null;
  learned_at: string | null;
  learned_late: boolean;
}

export interface CQ3Answer {
  target: string;
  window: {
    start: string;
    end: string;
  };
  observed_callers: unknown[];
  declared_consumers: unknown[];
  trace_coverage_until: string | null;
}

export interface CQ4Answer {
  no_owner_record: unknown[];
  explicitly_unassigned: unknown[];
}

export type CQ5Answer = ({
  cache: string;
  id: string;
  strength: string;
  booking_state_if_unavailable: string;
  can_fail_without_stopping: boolean;
  fallback: string | null;
  capacity_condition: string | null;
  capacity_condition_verified: boolean;
  why: string[];
})[];

export type CQ6Answer = ({
  consumer: string;
  group: string;
  mode: string;
  members: unknown[];
  state_with_one_member_unavailable: string;
  members_share_a_failure_domain: boolean;
  state_if_a_shared_domain_fails: string;
  explanation: string;
})[];

export interface CQ7Answer {
  summary: Record<string, unknown>;
  deployment: unknown[];
  telemetry: unknown[];
  "late-correction": unknown[];
  "declared-change": unknown[];
  other: unknown[];
}

export interface CQ8Answer {
  decision_scope: string;
  stale_after_seconds: number;
  lacking: ({
    resource: string;
    id: string;
    problem: string;
    age_seconds: number | null;
    /** absent when the series has no point at all */
    last_point_at?: string | null;
  })[];
}

export interface CQ9Answer {
  source: string;
  would_disappear: unknown[];
}

/** Observations to fit the twin to. The dataset declares its origin; one that names a generator cannot be declared measured. */
export interface CalibrationRequest {
  dataset: Record<string, unknown>;
  evaluate_heldout?: boolean;
  seeds?: number;
}

export interface Capabilities {
  capabilities: ({
    name: string;
    role: string;
    description: string;
    /** JSON Schema of the arguments */
    arguments: Record<string, unknown>;
  })[];
  not_available: string[];
  model_required: boolean;
  budget: {
    calls_per_session: number;
  };
  note: string;
}

export interface CapabilityCall {
  arguments?: Record<string, unknown>;
}

/** Facts, inferences, forecasts and proposed actions are always kept apart. */
export interface CapabilityResult {
  capability: string;
  tenant: string;
  facts: unknown[];
  inferences: unknown[];
  forecasts: unknown[];
  proposed_actions: unknown[];
  evidence: unknown[];
  limitations: unknown[];
}

/** A what-if failure scenario. With no `model`, one is derived from the caller's recorded graph by stated rules. The scenario runs on the model only; nothing is injected anywhere. */
export interface CascadeRequest {
  model?: Record<string, unknown> | null;
  scenario: Record<string, unknown>;
  seeds?: number;
  interventions?: (Record<string, unknown>)[];
  criticality?: boolean;
  valid_at?: string | null;
  known_at?: string | null;
}

/** A failure scenario run on a model. Conditional on the scenario and the model; not a forecast of an outage. */
export interface CascadeSimulation {
  model: {
    from: "request" | "graph";
    nodes: number;
    groups: number;
    dependencies: number;
    unreviewed_inferred: number;
  };
  result: {
    schema: string;
    conditional_on_scenario: true;
    mechanisms: string[];
    horizon_s: number;
    stochastic: boolean;
    runs: number;
    blast_radius: Record<string, unknown>;
    weighted_loss_s: Record<string, unknown>;
    recovery: Record<string, unknown>;
    nodes: unknown[];
    detail: Record<string, unknown>;
    truncated_runs: number;
    notes: string[];
    meaning: string[];
  };
  comparison: Record<string, unknown> | null;
  criticality: Record<string, unknown> | null;
  executes_nothing: true;
}

export interface Clock {
  /** UTC timestamp, microsecond precision */
  now: string;
  /** says in words whether the clock is fixed or live */
  clock: string;
  timeline_marks: string[];
}

export interface CompareRequest {
  scenario_id: string;
  seeds?: number[] | null;
  weights?: Record<string, unknown> | null;
  candidates?: (Record<string, unknown>)[] | null;
  wait_seconds?: number;
}

export interface Conflict {
  id: number;
  assertion_a: string;
  assertion_b: string;
  reason: string;
  /** UTC timestamp, microsecond precision */
  detected_at: string;
  resolution: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  status: string;
  note: string;
  decisions: ({
    decision: string;
    preferred_assertion: string | null;
    rationale: string;
    decided_by: string;
    /** UTC timestamp, microsecond precision */
    decided_at: string;
  })[];
}

export interface ConflictDecision {
  decision: "prefer" | "both-valid" | "reopen";
  rationale: string;
  preferred_assertion?: string | null;
}

export interface Decision {
  decision_id: string;
  proposal_id: string;
  state: string;
  /** The typed change a proposal asks for. The digest binds approvals to exactly this plan. */
  plan: {
    from: number;
    to: number;
    operation: string;
    bounds: {
      minimum: number;
      maximum: number;
      maximum_step: number;
    };
    expected_version: string;
    /** UTC timestamp, microsecond precision */
    expires_at: string;
    /** UTC timestamp, microsecond precision */
    issued_at: string;
    policy_version: string;
    mode: string;
    target_uid: string;
    scenario_id: string;
    experiment_id: string;
    snapshot_id: string;
    verification: {
      p95_limit_ms: number;
      window_seconds: number;
    };
    compensation: {
      operation: string;
      to: number;
    };
  };
  digest: string;
  digest_valid: boolean;
  created_by: string;
  actor_kind: string;
  timeline: ({
    seq: number;
    from_state: string | null;
    to_state: string;
    actor: string;
    /** UTC timestamp, microsecond precision */
    at: string;
    detail: Record<string, unknown>;
  })[];
  policy_decisions: ({
    seq: number;
    step: string;
    engine: string;
    policy_version: string;
    decision: string;
    reasons: ({
      code: string;
      detail: string;
    })[];
    input_digest: string;
    /** UTC timestamp, microsecond precision */
    at: string;
  })[];
  approvals: ({
    approver: string;
    decision: string;
    digest: string;
    /** UTC timestamp, microsecond precision */
    at: string;
  })[];
  executions: ({
    step: string;
    status: string;
    idempotency_key: string;
    /** UTC timestamp, microsecond precision */
    at: string;
    before_state: null | SimulatedTarget;
    after_state: null | SimulatedTarget;
  })[];
  verification: Record<string, unknown> | null;
  snapshot: Record<string, unknown>;
  experiment: Record<string, unknown>;
  why_denied: ({
    code: string;
    detail: string;
  })[];
  fresh_approval_required_if: string[];
  reproduce: Record<string, string>;
}

export interface Diff {
  from: {
    /** UTC timestamp, microsecond precision */
    valid_at: string;
    /** UTC timestamp, microsecond precision */
    known_at: string;
  };
  to: {
    /** UTC timestamp, microsecond precision */
    valid_at: string;
    /** UTC timestamp, microsecond precision */
    known_at: string;
  };
  summary: Record<string, number>;
  limitations: string[];
  changes: ({
    change: "added" | "removed" | "updated";
    what: "resource" | "relationship";
    reason: string;
  })[];
}

/** Desired configuration compared with what was observed. Never a write: nothing is reconciled. */
export interface Drift {
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  snapshot_id: string;
  summary: Record<string, number>;
  desired_without_resource: string[];
  compared_fields: string[];
  limitations: string[];
  items: ({
    resource: string;
    resource_label: string;
    present: boolean;
    desired: string;
    address: string | null;
    plan_actions: string[];
    status: "drift" | "planned-change" | "not-comparable" | "in-sync";
    evidence: string[];
    reviewed_by: string | null;
    fields: ({
      field: string;
      desired: unknown;
      observed: unknown;
      status: "match" | "differs" | "not-comparable";
    })[];
  })[];
}

export interface Edge {
  assertion_id: string;
  kind: string;
  subject: string;
  predicate: string;
  object: string;
  subject_label: string;
  object_label: string;
  /** UTC timestamp, microsecond precision */
  valid_from: string;
  valid_to: string | null;
  /** UTC timestamp, microsecond precision */
  recorded_from: string;
  recorded_to: string | null;
  evidence_kind: string;
  origin: string;
  source: string;
  confidence: number | null;
  details: Record<string, unknown>;
}

/** One page of a list; `total` counts all matching rows. */
export interface EquationPage {
  items: EquationProposal[];
  total: number;
  limit: number;
  offset: number;
  next_offset?: number | null;
  note?: string;
}

/** An equation a discovery tool proposes. It is data: no expression is evaluated and no model reads it. */
export interface EquationProposal {
  proposal_id: string;
  experiment_id: string;
  bundle_digest: string;
  target: string;
  expression: string;
  claimed_fit: Record<string, unknown> | null;
  tool: string;
  status: "proposed" | "accepted" | "rejected";
  submitted_by: string;
  /** UTC timestamp, microsecond precision */
  submitted_at: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  rationale: string | null;
  claimed_fit_verified: false;
  in_use: false;
  note: string;
}

export interface EquationRequest {
  experiment_id: string;
  bundle_digest: string;
  target: string;
  expression: string;
  tool: string;
  claimed_fit?: Record<string, unknown> | null;
}

export interface EquationReview {
  decision: "accept" | "reject";
  rationale: string;
}

/** Envelopes for the caller's own tenant. Each one is checked, redacted and reconciled by the same pipeline as a fixture; an envelope that names another tenant is refused before it is stored. */
export interface EventBatch {
  envelopes: (Record<string, unknown>)[];
  classification?: "inventory" | "telemetry" | "billing" | "security" | "deployment";
}

/** What a batch added to the ingestion log and what the materializer then applied. */
export interface EventBatchResult {
  published: number;
  repeated: number;
  quarantine_reasons: Record<string, unknown>;
  health: IngestHealth;
  applied: {
    received: number;
    accepted: number;
    duplicates: number;
    conflicts: number;
    quarantined: number;
    unchanged: number;
    tombstones: number;
  };
}

export interface EvidenceBundle {
  contract: string;
  contract_version: string;
  /** de-identified reference, never the tenant id */
  tenant_ref: unknown;
  /** UTC timestamp, microsecond precision */
  generated_at: string;
  data_label: string;
  assertions: (Record<string, unknown>)[];
  manifest: unknown[];
  bundle_digest: string;
}

/** A background simulation job. `result` and `manifest` are null until it finishes. */
export interface Experiment {
  experiment_id: string;
  scenario_id: string;
  kind: "run" | "benchmark" | "plan-comparison";
  status: "queued" | "running" | "succeeded" | "failed" | "canceled" | "timed_out";
  request: Record<string, unknown>;
  /** null until the job succeeds; then the result type that matches `kind` */
  result: null | RunResult | PlanResult | BenchmarkResult;
  manifest: null | ExperimentManifest;
  error: string | null;
  created_by: string;
  /** UTC timestamp, microsecond precision */
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  progress: null | {
    done: number;
    total: number;
    unit: string;
  };
  limitations: string[];
  /** true when this answer repeats an earlier request with the same Idempotency-Key */
  idempotent_replay?: boolean;
}

/** De-identified export of one finished experiment. Nothing is sent anywhere. */
export interface ExperimentBundle {
  bundle: Record<string, unknown>;
  bundle_digest: string;
  experiment_id: string;
  de_identified: true;
  excluded: unknown[];
}

/** A list returned whole. */
export interface ExperimentList {
  items: ({
    experiment_id: string;
    scenario_id: string;
    kind: "run" | "benchmark" | "plan-comparison";
    status: "queued" | "running" | "succeeded" | "failed" | "canceled" | "timed_out";
    created_by: string;
    /** UTC timestamp, microsecond precision */
    created_at: string;
    finished_at: string | null;
  })[];
}

/** Everything needed to recompute the result: inputs, configuration and digests. */
export interface ExperimentManifest {
  experiment_id: string;
  scenario_id: string;
  kind: "run" | "benchmark" | "plan-comparison";
  request: Record<string, unknown>;
  /** The simulation model's configuration; sections not listed here are open objects. */
  config: {
    model_version: string;
    calibration: {
      status: string;
      evidence: string;
      valid_arrival_rate_rps: number[];
      valid_api_pods: number[];
    };
    api: {
      ready_pods: number;
    };
    slo: {
      accept_p95_ms: number;
      confirmation_queue_age_s: number;
      max_time_outside_fraction: number;
    };
    price_table: {
      version: string;
      currency: string;
      api_pod_hour: number;
    };
  };
  config_digest: string;
  result_digest: string;
  model_version: string;
  forecast_revision: string;
  graph_inputs: Record<string, {
    value: unknown;
    what: string;
    evidence: string[];
  }>;
  interventions: unknown[];
  snapshot: Snapshot;
  demand_history: {
    available: boolean;
  };
  replay: string;
  tenant_id: string;
}

export interface ExperimentReplay {
  experiment_id: string;
  stored_result_digest: string;
  replayed_result_digest: string;
  matches: boolean;
  tolerance: string;
}

export interface ExperimentRequest {
  scenario_id: string;
  kind?: string;
  controller?: string | null;
  seed?: number | null;
  seeds?: number[] | null;
  overrides?: Record<string, unknown> | null;
  interventions?: (Record<string, unknown>)[] | null;
  weights?: Record<string, unknown> | null;
  candidates?: (Record<string, unknown>)[] | null;
}

export interface Explanation {
  facts: ({
    question: string;
    answer: string[];
    bound: number | null;
    bound_kind: string;
    within_budget: boolean;
    sources: Record<string, {
      value: unknown;
      what: string;
      evidence: string[];
    }>;
  })[];
  evidence: string[];
  limitations: string[];
}

export interface ExternalFindings {
  total: number;
  limit: number;
  offset: number;
  tenant_ref: string;
  items: ({
    source_system: string;
    finding_ref: string;
    resource_id: string;
    category: string;
    severity: string;
    status: string;
    title: string;
    observed_at: string;
    imports: number;
    origin: string;
  })[];
}

export interface ExternalFindingsImport {
  contract: string;
  source_system: string;
  envelope_digest: string;
  new: number;
  updated: number;
  note: string;
  rejected: ({
    index: number;
    reason: string;
  })[];
}

export interface FindingSuppression {
  detector: string;
  subject?: string;
  reason: string;
  expires_at: string;
}

export interface FindingTriage {
  state: "open" | "acknowledged" | "dismissed" | "resolved";
  note?: string | null;
  feedback?: "useful" | "not_useful" | null;
}

/** A forecast of demand only. Nothing is stored. */
export interface Forecast {
  /** `ok`, or `unknown` with a `reason` and no points when there is nothing to forecast from */
  status: string;
  points: ({
    offset_s: number;
    point: number;
    low: number;
    high: number;
  })[];
  reason?: string;
  model?: string;
  model_revision?: string;
  params?: Record<string, unknown>;
  horizon_s?: number;
  training_window?: Record<string, unknown>;
  feature_lag_steps?: number;
  label?: string;
  note?: string;
  interval?: {
    nominal: number;
    basis: string;
    available: boolean;
  };
  vintage?: {
    /** UTC timestamp, microsecond precision */
    created_at: string;
    last_observation_at: string;
    series_id: string;
    unit: string;
    origin: string;
  };
  recent_observations?: {
    step_s: number;
    ends_at: string;
    values: number[];
  };
}

/** Backtest of the forecast models. With no demand history only `status` (`unknown`) and `reason` are present. */
export interface ForecastEvaluation {
  status?: string;
  reason?: string;
  model_revision?: string;
  points?: number;
  step_s?: number;
  period_steps?: number;
  missing_points?: number;
  windows?: Record<string, [number, number]>;
  note?: string;
  series_id?: string;
  origin?: string;
  tree_model?: {
    trained: boolean;
    model?: string;
    status?: string;
    reason?: string;
  };
  horizons?: ({
    horizon_s: number;
    selected: string | null;
    models: ({
      model: string;
      validation?: {
        wape: number | null;
        mae: number | null;
        bias: number | null;
        n: number;
        defined?: boolean;
      };
      test?: {
        wape: number | null;
        mae: number | null;
        bias: number | null;
        n: number;
        defined?: boolean;
      };
      interval?: {
        nominal: number;
        test_coverage: number | null;
        n?: number;
      };
    })[];
    horizon_steps?: number;
    selected_on?: string;
    strongest_on_test?: string | null;
    label?: string;
  })[];
}

export interface ForecastRequest {
  horizon_s?: number;
  model?: string | null;
  lag_steps?: number;
}

export interface Governance {
  settings: GovernanceSettings;
  modes: ({
    mode: string;
    permits: string;
  })[];
  policy: null | {
    policy_version: string;
    allowed_operations: string[];
    required_approvals: number;
    proposal_ttl_seconds: number;
    cooldown_seconds: number;
    max_actions_per_hour: number;
    max_snapshot_age_seconds: number;
    max_metric_age_seconds: number;
    lab_profile_enabled: boolean;
  };
  policy_engine: string;
  executor: string;
  executor_calls: number;
  simulated_targets: SimulatedTarget[];
  production_execution: string;
}

export interface GovernanceSettings {
  mode: string;
  kill_switch: boolean;
  /** `default` until someone changes the settings */
  updated_by: string;
  updated_at: string | null;
  permits: string;
  is_default: boolean;
}

export interface GovernanceUpdate {
  mode?: string | null;
  kill_switch?: boolean | null;
}

/** Answer to one bounded graph analytics query. `exact` is false when the budget cut the answer short or the method is an estimate. */
export interface GraphAnalytics {
  query: string;
  snapshot: string;
  exact: boolean;
  truncated: boolean;
  seconds: number;
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  described: string;
  limitations: string[];
  tenant?: string;
  algorithm_version?: string;
  cached?: boolean;
  count?: number;
  nodes?: string[];
  node_count?: number;
  edge_count?: number;
  per_hop?: number[];
  found?: boolean;
  hops?: number | null;
  path?: string[] | null;
  visited?: number;
  components?: number;
  cycles?: number;
  ranking?: unknown[];
  method?: string;
  offset?: number;
  limit?: number;
  domains?: number;
  domains_evaluated?: number;
  nodes_without_recorded_placement?: number;
  relies_on?: string[];
  /** which matrix or graph the figures were computed on */
  operator?: string;
  meaning?: string;
  eigenvalues?: number[];
  zero_eigenvalues?: number;
  algebraic_connectivity?: number;
  numerical_tolerance?: number;
  crossing?: unknown[];
  sides?: number[];
  sizes?: number[];
  bridges?: unknown[] | null;
  cut_nodes?: unknown[] | null;
  independent_cycles?: number;
  cells?: number;
  cell_sizes?: number[];
  is_orbit_partition?: boolean;
  orbit_sizes?: number[];
}

export interface GraphPath {
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  source: {
    id: string;
    label: string;
  };
  target: {
    id: string;
    label: string;
  };
  found: boolean;
  /** null when no chain links the two */
  length: number | null;
  evidence: string[];
  limitations: string[];
  hops: ({
    from: string;
    from_label: string;
    to: string;
    to_label: string;
    direction: "forward" | "reverse";
    statement: Edge;
  })[];
}

/** One bounded analytics query on the caller's graph at a valid time and a knowledge time. */
export interface GraphQuery {
  query: "summary" | "reach" | "shortest_path" | "components" | "dependents_ranking" | "bottlenecks" | "spectrum" | "weakest_cut" | "clusters" | "topology" | "symmetry" | "orbits" | "failure_domains" | "redundancy" | "communities";
  k?: number;
  weighted?: boolean;
  node?: string | null;
  target?: string | null;
  direction?: "out" | "in" | "both";
  depth?: number | null;
  layers?: ("resource" | "service" | "iam" | "connectivity" | "observability" | "financial" | "organizational" | "failure-domain" | "governance")[] | null;
  max_nodes?: number;
  max_seconds?: number;
  top?: number;
  limit?: number;
  offset?: number;
  valid_at?: string | null;
  known_at?: string | null;
}

export interface Health {
  status: string;
  version: string;
  mode_default: string;
  live_connectors: string;
}

export interface Identity {
  tenant: string;
  actor: string;
  roles: string[];
  kind: string;
  permissions: string[];
  identity_note: string;
}

export interface Impact {
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  unavailable: ({
    id: string;
    label: string;
  })[];
  limitations: string[];
  capabilities: ({
    capability: string;
    label: string;
    state: string;
    supporters: ({
      entity: string;
      label: string;
      function: string | null;
      state: string;
      reasons: string[];
      evidence: string[];
      supports_assertion: string;
      contested: ({
        provider: string;
        claimed_strengths: Record<string, string>;
      })[];
    })[];
  })[];
}

/** An incident with ranked hypotheses and a recommendation. Advice only: no proposal is created and nothing is executed. */
export interface Incident {
  incident_id: string;
  service_id: string;
  started_at: string;
  created_at: string;
  created_by: string;
  outcome: "recommend" | "escalate" | "review" | "abstain" | "rate_limited";
  runbook_id: string | null;
  runbook_version: string | null;
  symptoms: string[];
  correlation: {
    hypotheses: unknown[];
    leading: string | null;
    ambiguous: boolean;
    enough_evidence: boolean;
    uncertainty: string[];
    /** What else reaches a dependency recorded as unhealthy. Reach in the recorded graph, not a forecast. Absent on incidents recorded before this existed. */
    shared_dependencies?: {
      note: string;
      items: ({
        resource: string;
        others_relying: string[];
        others_relying_count: number;
        their_owners: string[];
      })[];
    };
  };
  recommendation: {
    outcome: string;
    reason: string;
    runbook: Record<string, unknown> | null;
  };
  executes_nothing: true;
  catalog_version: string;
  repeated?: boolean;
}

/** An incident on one of the caller's services. Symptoms are typed; free text is not accepted. */
export interface IncidentReport {
  service_id: string;
  started_at: string;
  symptoms: ("latency" | "errors" | "unavailable" | "queue_backlog" | "saturation")[];
  baseline_valid_at?: string | null;
}

export interface Incidents {
  total: number;
  limit: number;
  offset: number;
  items: ({
    incident_id: string;
    service_id: string;
    started_at: string;
    created_at: string;
    outcome: string;
  })[];
}

/** Lag and failures of the durable ingestion log, counted for the caller's tenant only. */
export interface IngestHealth {
  consumer: string;
  waiting: number;
  oldest_waiting_received_at: string | null;
  set_aside: number;
  retrying: number;
  backlog_limit: number;
  accepting: boolean;
  set_aside_records?: ({
    seq: number;
    source: string;
    event_id: string;
    attempts: number;
    reason: string;
    updated_at: string;
  })[];
}

export interface IngestionRequest {
  pack: "inventory" | "catalog" | "operations" | "owner-correction" | "all";
  until?: string | null;
}

/** Result of loading a named synthetic fixture pack. This route loads fixture packs only; envelopes go through POST /v1/ingest/events. */
export interface IngestionResult {
  pack: string;
  tenant: string;
  inference: Record<string, unknown>;
  projected_outbox_rows: number;
  idempotent_replay: boolean;
  steps: ({
    at: string;
    kind: string;
    file: string;
  })[];
}

export interface InjectRequest {
  fault?: Record<string, unknown> | null;
  controllers?: string[] | null;
  redeploy?: boolean;
}

export interface Integrations {
  statuses: string[];
  rows: ({
    integration: string;
    capability: string;
    status: string;
    live_contact?: boolean;
    evidence?: string;
    blocker?: string;
  })[];
}

/** A failure scenario that was kept, with the request as run. A conditional what-if on a model: not a forecast of an outage. */
export interface KeptCascadeSimulation {
  simulation_id: string;
  recorded_at: string;
  recorded_by: string;
  model_from: "request" | "graph";
  request_digest: string;
  graph_snapshot: string | null;
  nodes: number;
  dependencies: number;
  unreviewed_inferred: number;
  shocks: unknown[];
  horizon_s: number | null;
  runs: number | null;
  blast_radius: Record<string, unknown> | null;
  conditional_on_scenario: true;
  is_forecast: false;
  authorizes_change: false;
  request?: Record<string, unknown>;
  answer?: CascadeSimulation;
  repeated?: boolean;
}

export interface KeptCascadeSimulations {
  total: number;
  limit: number;
  offset: number;
  items: KeptCascadeSimulation[];
}

/** A plan or abstention that was kept, with the problem it answered. Advice given once: not a proposal, and its figures are those of the stated problem. */
export interface KeptResourcePlan {
  plan_id: string;
  recorded_at: string;
  recorded_by: string;
  status: "plan" | "abstain";
  problem_digest: string;
  model_gate_source: string | null;
  variables: number;
  abstention_reason: string | null;
  cost_per_hour: number | null;
  is_proposal: false;
  authorizes_change: false;
  problem?: Record<string, unknown>;
  result?: ResourcePlan;
  repeated?: boolean;
}

export interface KeptResourcePlans {
  total: number;
  limit: number;
  offset: number;
  items: KeptResourcePlan[];
}

/** Mapper coverage is fixture-tested; it says nothing about a live connector. */
export interface Mappings {
  note: string;
  mapper_coverage: ({
    pack: string;
    version: string;
    provider: string;
    native_kind: string;
    family: string;
    canonical_class: string;
    status: string;
  })[];
}

export interface Modules {
  version: string;
  constraint_note: string;
  modules: ({
    number: string;
    iri: string;
    version_iri: string;
    title: string;
    depth: string;
    competency_question: string;
    classes: string[];
    relations: string[];
  })[];
  deprecations: ({
    term: string;
    successor: string | null;
  })[];
  changes: ({
    version: string;
    date: string | null;
    entries: string[];
  })[];
}

export interface Neighborhood {
  tenant: string;
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  center: string;
  depth: number;
  direction: "out" | "in" | "both";
  truncated: boolean;
  predicates: string[] | null;
  nodes: Resource[];
  edges: Edge[];
  unresolved: ({
    assertion_id: string;
    predicate: string;
    /** id of the endpoint that is not in this view */
    missing: string;
  })[];
  owner: Owner;
}

export interface Owner {
  status: "assigned" | "explicitly-unassigned" | "unknown" | "contested";
  owner: string | null;
  label: string | null;
  assertions: Edge[];
}

/** Comparison of candidate plans on the simulation model. It recommends at most one governed first step and dispatches nothing. */
export interface PlanResult {
  /** recommend, no-action or infeasible */
  decision: string;
  recommendation: null | {
    candidate: string;
    target_replicas: number;
    /** null when the recommendation is to take no action */
    first_step: null | {
      from: number;
      to: number;
      operation?: string;
    };
    why: string;
    note?: string;
    steps_required?: number;
    cost?: number;
  };
  candidates: ({
    candidate: string;
    status: string;
    reasons: ({
      gate: string;
      detail: string;
      arithmetic?: string[];
    })[];
    executable_as_proposal: boolean;
    is_no_op: boolean;
    metrics?: {
      capacity_seconds: number;
      modeled_cost: number | null;
      nominal_p95_ms: number | null;
      worst_p95_ms: number | null;
      worst_failed_request_fraction: number;
      worst_confirmation_queue_age_s: number;
      runs: number;
      scenarios_completed: number;
    };
    cost?: number;
    rank?: number;
    pareto_efficient?: boolean;
    note?: string;
    replicas?: number;
    evaluated?: boolean;
  })[];
  rejected: ({
    candidate: string;
    reasons: ({
      gate: string;
      detail: string;
      arithmetic?: string[];
    })[];
  })[];
  pareto_frontier: string[];
  sensitivity: Record<string, {
    best: string | null;
    changes_recommendation: boolean;
    weights: Record<string, number>;
  }>;
  no_action_baseline: null | {
    candidate: string;
    meets_objectives: boolean;
    reasons: ({
      gate: string;
      detail: string;
      arithmetic?: string[];
    })[];
    status: string;
    metrics?: {
      capacity_seconds: number;
      modeled_cost: number | null;
      nominal_p95_ms: number | null;
      worst_p95_ms: number | null;
      worst_failed_request_fraction: number;
      worst_confirmation_queue_age_s: number;
      runs: number;
      scenarios_completed: number;
    };
  };
  weights: Record<string, number>;
  weight_units: Record<string, string>;
  hard_gates: string[];
  notes: string[];
  current_replicas: number;
  bounds: {
    minimum: number;
    maximum: number;
    maximum_step: number;
  };
  seeds: number[];
  uncertainty_scenarios: string[];
  data_label: string;
  feasible: string[];
  kind: string;
  infeasibility_report?: unknown;
}

/** Rule answers on recorded facts. Unknown and stale are not passes; the summary is not a compliance statement. */
export interface PostureEvaluation {
  pack: Record<string, unknown>;
  tenant: string;
  valid_at: string;
  known_at: string;
  parameters: Record<string, unknown>;
  total: number;
  limit: number;
  offset: number;
  results: ({
    rule_id: string;
    rule_version: string;
    resource_id: string;
    label: string;
    class: string;
    status: "pass" | "fail" | "unknown" | "stale";
    reason: string;
    severity: string;
    evidence: unknown[];
    relied_on_by: number;
    priority: number | null;
    exception: Record<string, unknown> | null;
    remediation_suggestion: string | null;
  })[];
  summary: {
    by_rule: Record<string, unknown>;
    totals: Record<string, unknown>;
    excepted: number;
    note: string;
  };
  coverage_gaps: unknown[];
  limitations: string[];
}

export interface PostureException {
  rule_id: string;
  resource_id: string;
  owner: string;
  justification: string;
  expires_at: string;
}

export interface PostureExceptionRecord {
  exception_id: string;
  rule_id: string;
  resource_id: string;
  owner: string;
  justification: string;
  created_by: string;
  created_at: string;
  expires_at: string;
  active: boolean;
}

export interface PostureExceptions {
  total: number;
  limit: number;
  offset: number;
  items: PostureExceptionRecord[];
}

/** One kept posture evaluation: rule answers on recorded facts at one time, and what changed since the one before. Not a compliance statement. */
export interface PostureRecord {
  evaluation_id: string;
  recorded_at: string;
  recorded_by: string;
  valid_at: string;
  known_at: string;
  answers_digest: string;
  pack: {
    id: string;
    version: string;
  };
  rule_ids: string[];
  parameters: Record<string, unknown>;
  totals: {
    pass: number;
    fail: number;
    unknown: number;
    stale: number;
  };
  excepted: number;
  answers_recorded: number;
  since_previous: {
    previous: string | null;
    comparable: boolean;
    reason: string | null;
    previous_recorded_at?: string;
    unchanged?: boolean;
    counts?: Record<string, number>;
    new_failures?: (Record<string, unknown>)[];
    resolved?: (Record<string, unknown>)[];
    no_longer_evaluated?: (Record<string, unknown>)[];
    no_longer_decided?: (Record<string, unknown>)[];
    listed_at_most?: number;
    meaning?: Record<string, unknown>;
  };
  repeated?: boolean;
  answers?: ({
    rule_id: string;
    resource_id: string;
    status: "pass" | "fail" | "unknown" | "stale";
    excepted: boolean;
  })[];
}

export interface PostureRecords {
  total: number;
  limit: number;
  offset: number;
  items: PostureRecord[];
}

export interface PostureRules {
  pack: Record<string, unknown>;
  rules: ({
    id: string;
    version: string;
    title: string;
    severity: string;
    applies_to: string[];
    check: Record<string, unknown>;
    remediation: string;
  })[];
  parameters: Record<string, unknown>;
  statuses: string[];
}

/** Every error response. Extra members depend on the problem (for example `errors` or `retry_after_seconds`). */
export interface Problem {
  type: string;
  title: string;
  status: number;
  detail: string;
  instance: string;
  request_id: string | null;
  errors?: ({
    field: string;
    problem: string;
  })[];
  retry_after_seconds?: number;
}

/** A typed recommendation and its state. Nothing is dispatched automatically; only the simulated executor exists. */
export interface Proposal {
  proposal_id: string;
  state: string;
  terminal: boolean;
  /** The typed change a proposal asks for. The digest binds approvals to exactly this plan. */
  plan: {
    from: number;
    to: number;
    operation: string;
    bounds: {
      minimum: number;
      maximum: number;
      maximum_step: number;
    };
    expected_version: string;
    /** UTC timestamp, microsecond precision */
    expires_at: string;
    /** UTC timestamp, microsecond precision */
    issued_at: string;
    policy_version: string;
    mode: string;
    target_uid: string;
    scenario_id: string;
    experiment_id: string;
    snapshot_id: string;
    verification: {
      p95_limit_ms: number;
      window_seconds: number;
    };
    compensation: {
      operation: string;
      to: number;
    };
  };
  digest: string;
  created_by: string;
  actor_kind: string;
  /** UTC timestamp, microsecond precision */
  created_at: string;
  reasons: ({
    code: string;
    detail: string;
  })[];
  verification: Record<string, unknown> | null;
  decision_id: string;
  automatic_dispatch: false;
  executor: string;
  /** the calibration gate's answer when the proposal was made; null for a proposal recorded before this field existed */
  model_basis: null | {
    model_id: string | null;
    model_state: string;
    data_origin: string | null;
    checked_at: Record<string, unknown>;
    supports_change_outside_simulation: boolean;
    reasons: string[];
    meaning: string;
  };
  /** true when this answer repeats an earlier request with the same Idempotency-Key */
  idempotent_replay?: boolean;
  note?: string;
}

/** A list returned whole. */
export interface ProposalList {
  items: ({
    proposal_id: string;
    state: string;
    created_by: string;
    /** UTC timestamp, microsecond precision */
    created_at: string;
    from: number;
    to: number;
    mode: string;
  })[];
}

/** What a client may say. Everything else in the plan is computed by the server from trusted state. */
export interface ProposalRequest {
  scenario_id: string;
  experiment_id: string;
  to: number;
  mode?: string;
  operation?: string;
  target_uid?: string | null;
  bounds?: Bounds | null;
  idempotency_key?: string | null;
}

export interface Quality {
  /** UTC timestamp, microsecond precision */
  as_of: string;
  source_stale_after_seconds: number;
  stale_sources: string[];
  sources: ({
    source: string;
    scope: string;
    native_kind: string;
    status: string;
    records: number | null;
    last_complete_at: string | null;
    age_seconds: number | null;
    stale: boolean;
  })[];
  source_summary: Record<string, unknown>;
  unmapped_kinds: unknown[];
  quarantine: unknown[];
  conflicts: unknown[];
  event_id_conflicts: number;
  unresolved_references: unknown[];
  name_reuse: unknown[];
  metric_freshness: unknown[];
  projection: Record<string, unknown>;
  model_validation: Record<string, unknown>;
  mapper_coverage: unknown[];
  live_connectors: Record<string, unknown>;
  counts: Record<string, unknown>;
  events_by_source: unknown[];
}

export interface QuestionAnswer {
  question_id: string;
  question: string;
  /** shape depends on the question */
  answer: unknown;
  /** valid_at and known_at for a question about one moment; `from` and `to` (each with valid_at, known_at, snapshot_id) for a comparison; empty for a question about the vocabulary */
  time_scope: Record<string, unknown>;
  /** null when the answer does not rest on one stored snapshot */
  snapshot_id: string | null;
  evidence: string[];
  uncertainty: string;
  limitations: string[];
}

/** The plan comparison behind CQ15 is still running: repeat the same request to poll. */
export interface QuestionJob {
  question_id: string;
  status: "queued" | "running";
  experiment_id: string;
  /** null until the first candidate is reached */
  progress: Record<string, unknown> | null;
  poll: string;
}

/** A list returned whole. */
export interface QuestionList {
  items: ({
    id: number;
    question: string;
  })[];
}

export interface Resource {
  id: string;
  /** canonical class (local name) */
  class: string;
  /** domain module of the class, or Unclassified */
  family: string;
  provider: string;
  native_kind: string;
  origin: "synthetic" | "real";
  /** false when the resource is only referred to, or absent at this time */
  present: boolean;
  label: string;
  attributes: Record<string, unknown>;
  sources: ({
    source: string;
    assertion_id: string;
    evidence_kind: string;
    /** UTC timestamp, microsecond precision */
    valid_from: string;
    /** UTC timestamp, microsecond precision */
    recorded_from: string;
  })[];
  merged_ids?: string[];
}

export interface ResourceDetail {
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  resource: Resource;
  provenance: {
    provider: string;
    native_kind: string;
    source_scope: string | null;
    origin: string;
    /** always withheld */
    native_id: string;
  };
  owner: Owner;
  relationships: {
    outgoing: Edge[];
    incoming: Edge[];
  };
  dependencies: ({
    provider: string;
    condition: string;
    strength: string;
    contested: boolean;
    provider_label: string;
  })[];
  freshness: {
    /** UTC timestamp, microsecond precision */
    as_of: string;
    stale_after_seconds: number;
    note: string;
    sources: ({
      source: string;
      /** UTC timestamp, microsecond precision */
      last_reported_at: string;
      age_seconds: number;
      stale: boolean;
    })[];
  };
  metric_series: ({
    series_id: string;
    name: string;
    unit: string;
    origin: string;
  })[];
  history: (Record<string, unknown>)[];
  merged?: {
    requested: string;
    resolved_to: string;
    members: string[];
  };
}

export interface ResourceList {
  /** UTC timestamp, microsecond precision */
  valid_at: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  total: number;
  limit: number;
  offset: number;
  next_offset: number | null;
  items: Resource[];
}

/** A plan over several resources, or an abstention with its reason. Advice only: no constraint was relaxed and nothing was changed. */
export interface ResourcePlan {
  schema: string;
  status: "plan" | "abstain";
  abstention: Record<string, unknown> | null;
  recommended: Record<string, unknown> | null;
  hard_constraints_relaxed: false;
  executes_nothing: true;
  creates_proposal: false;
  model_gate_source: string | null;
  solver?: Record<string, unknown>;
  baselines?: Record<string, unknown>;
  rejected?: unknown[];
  rejected_by_constraint?: Record<string, unknown>;
  decision_record?: Record<string, unknown>;
  frontier?: unknown[];
  frontier_size?: number;
  feasible_candidates?: number;
  cheapest_feasible?: Record<string, unknown>;
  sensitivity?: Record<string, unknown>;
  infeasibility?: Record<string, unknown>;
  target?: Record<string, unknown>;
  context?: {
    resources: string[];
    open_structural_findings: unknown[];
    standing_posture_failures: unknown[];
    review_suggested: boolean;
    changes_the_plan: false;
    authorizes_nothing: true;
    note: string;
  };
}

/** A planning problem over several resources. With `twin_model_id`, the server takes the model gate from the caller's own calibration registry for the stated load; a gate written into the problem is then ignored. */
export interface ResourcePlanRequest {
  problem: Record<string, unknown>;
  time_budget_s?: number;
  twin_model_id?: string | null;
  gate_api_pods?: number | null;
  concerns?: string[] | null;
}

export interface ReviewRequest {
  decision: string;
  digest: string;
}

/** Result of one simulated run. Synthetic model output, never a measurement. */
export interface RunResult {
  summary: {
    p50_ms: number | null;
    p95_ms: number | null;
    p99_ms: number | null;
    failed_request_fraction: number;
    time_outside_slo_s: number;
    max_confirmation_queue_age_s: number;
    time_to_recover_s: number | null;
    capacity_seconds: number;
    /** null when the price table has no usable price */
    modeled_cost: number | null;
    scale_events: number;
    accept_slo_met: boolean;
    confirmation_slo_met: boolean;
  };
  metrics: {
    measured_window_s: number;
    modeled_cost: {
      amount: number | null;
      currency: string | null;
      kind: string;
      price_table_version: string | null;
      status?: string;
      reason?: string;
    };
  };
  scale_log: (Record<string, unknown>)[];
  controller: Record<string, unknown>;
  counters: Record<string, number>;
  conservation: {
    holds: boolean;
    confirmation_holds: boolean;
    identity: string;
  };
  limitations: string[];
  outside_calibrated_range: unknown[];
  interventions: unknown[];
  data_label: string;
  seed: number;
  duration_s: number;
  warmup_s: number;
  bucket_s: number;
  config_digest: string;
  model: string;
  model_version: string;
  /** left out when the request says `series=false` */
  series?: ({
    t: number;
    arrival_rps: number;
    p95_ms: number | null;
    queue: number;
    ready_pods: number;
    desired_pods: number;
    confirmation_age_s: number;
    db_in_use: number;
  })[];
  dependencies?: {
    state_seconds: {
      available: number;
      degraded: number;
      unavailable: number;
    };
    unknown_seconds: number;
    definitions: Record<string, string>;
    database: {
      members: number;
      write_quorum: number;
      members_up_at_end: number;
      standby: boolean;
      failover_time_s: number;
    };
    failovers: ({
      at_s: number;
      standby: boolean;
      restored_at_s: number | null;
      outage_s: number;
      restored_within_run: boolean;
      failed_requests_during: number;
    })[];
  };
}

export interface RunbookCatalog {
  version: string;
  never_automated: string[];
  escalations: Record<string, unknown>;
  note: string;
  runbooks: ({
    id: string;
    version: string;
    title: string;
    risk_class: string;
    owner: string;
    addresses: string[];
    allowed_actions: string[];
    allowed_targets: string[];
    prerequisites: string[];
    required_evidence: string[];
    approval_class: string;
    limits: Record<string, unknown>;
    verification: string[];
    rollback: string;
    execution: {
      path: string;
      connected: boolean;
      how: string;
    };
  })[];
}

/** A what-if on top of one snapshot. It never writes observed state. */
export interface Scenario {
  scenario_id: string;
  name: string;
  snapshot: Snapshot;
  parent_id: string | null;
  overrides: Record<string, unknown>;
  effective_overrides: Record<string, {
    value: unknown;
    set_in: string;
  }>;
  interventions: ({
    kind: string;
    at_s: number;
    factor?: number;
    value?: number;
  })[];
  /** The simulation model's configuration; sections not listed here are open objects. */
  config: {
    model_version: string;
    calibration: {
      status: string;
      evidence: string;
      valid_arrival_rate_rps: number[];
      valid_api_pods: number[];
    };
    api: {
      ready_pods: number;
    };
    slo: {
      accept_p95_ms: number;
      confirmation_queue_age_s: number;
      max_time_outside_fraction: number;
    };
    price_table: {
      version: string;
      currency: string;
      api_pod_hour: number;
    };
  };
  config_digest: string;
  model_version: string;
  graph_inputs: Record<string, {
    value: unknown;
    what: string;
    evidence: string[];
  }>;
  missing_graph_inputs: unknown[];
  target: null | {
    deployment_id: string;
    resource_version: string;
    generation: number;
    spec_replicas: number;
    ready_replicas: number;
    managed_by: unknown[];
  };
  assumptions: string;
  connection_budget: {
    limit: number;
    reserved: number;
    available: number;
    api_pool: number;
    worker_pools: number | null;
    api_pods: number;
    used: number;
    max_api_pods_api_only: number;
    max_api_pods: number | null;
    within_budget: boolean;
    explanation: string[];
  };
  created_by: string;
  /** UTC timestamp, microsecond precision */
  created_at: string;
  writes_observed_state: false;
}

/** One page of a list; `total` counts all matching rows. */
export interface ScenarioPage {
  items: ({
    scenario_id: string;
    name: string;
    snapshot_id: string;
    parent_id: string | null;
    config_digest: string;
    created_by: string;
    /** UTC timestamp, microsecond precision */
    created_at: string;
  })[];
  total: number;
  limit: number;
  offset: number;
  next_offset?: number | null;
}

export interface ScenarioRequest {
  name: string;
  snapshot_id?: string | null;
  parent_id?: string | null;
  overrides?: Record<string, unknown>;
  interventions?: (Record<string, unknown>)[];
}

/** State of the isolated synthetic target after an injection. No cluster exists behind it. */
export interface SimulatedTarget {
  target_uid: string;
  cluster_scope: string;
  namespace: string;
  replicas: number;
  resource_version: number;
  generation: number;
  controllers: string[];
  last_action_at: string | null;
  last_change_id: string | null;
  fault: Record<string, unknown> | null;
  seeded_from: string;
  kind: string;
}

/** A named point in valid time and knowledge time. Recording one writes no observed state. */
export interface Snapshot {
  snapshot_id: string;
  name: string | null;
  /** UTC timestamp, microsecond precision */
  as_of: string;
  /** UTC timestamp, microsecond precision */
  known_at: string;
  head_seq: number;
  digest: string;
  /** UTC timestamp, microsecond precision */
  created_at: string;
}

/** One page of a list; `total` counts all matching rows. */
export interface SnapshotPage {
  items: Snapshot[];
  total: number;
  limit: number;
  offset: number;
  next_offset?: number | null;
}

export interface SnapshotRequest {
  name?: string | null;
  as_of?: string | null;
  known_at?: string | null;
}

/** A stored structural finding. It is an input for a person: not a root cause and not an authorization. */
export interface StructuralFinding {
  finding_id: string;
  detector: string;
  subject: string;
  severity: "low" | "medium" | "high";
  confidence: number;
  state: "open" | "acknowledged" | "dismissed" | "resolved";
  first_seen: string;
  last_seen: string;
  occurrences: number;
  feedback: string | null;
  triaged_by: string | null;
  triaged_at: string | null;
  note: string | null;
  finding: Record<string, unknown>;
  suppressed_by: Record<string, unknown> | null;
}

export interface StructuralFindings {
  total: number;
  limit: number;
  offset: number;
  items: StructuralFinding[];
  feedback: Record<string, unknown>;
  limitations: string[];
}

/** One comparison of the caller's graph at two valid times. Every finding states that it is neither a root cause nor an authorization. */
export interface StructuralScan {
  tenant: string;
  engine_version: string;
  graph_before: string;
  graph_after: string;
  baseline_steps: number;
  baseline_sufficient: boolean;
  findings: ({
    finding_id: string;
    group_id: string;
    detector: string;
    subject: string;
    what: string;
    metric: string;
    severity: string;
    confidence: number;
    evidence: unknown[];
    evidence_count: number;
    coverage: string;
    uncertainty: string;
    benign_alternatives: string[];
    recommended_investigation: string;
    is_root_cause: false;
    authorizes_change: false;
  })[];
  groups: unknown[];
  considered: Record<string, unknown>;
  notes: string[];
  baseline_valid_at: string;
  valid_at: string;
  known_at: string;
  stored: Record<string, unknown> | null;
  coverage_gaps_used: unknown[];
  limitations: string[];
}

export interface StructuralSuppression {
  suppression_id: string;
  detector: string;
  subject: string;
  reason: string;
  created_by: string;
  created_at: string;
  expires_at: string;
  active: boolean;
}

export interface StructuralSuppressions {
  total: number;
  limit: number;
  offset: number;
  items: StructuralSuppression[];
}

export interface Term {
  iri: string;
  name: string;
  kind: "class" | "relation" | "property" | "individual";
  label: string;
  definition: string;
  domain_number: string | null;
  parents: string[];
  deprecated: boolean;
  successor: string | null;
  examples: string[];
  registry: Record<string, string>;
  provider_mappings: ({
    provider: string;
    native_kind: string;
    status: string;
  })[];
  constraints: (Record<string, unknown>)[];
  constrained_on: string[];
  query_examples: ({
    file: string;
    description: string;
    text: string;
  })[];
}

/** One page of a list; `total` counts all matching rows. */
export interface TermPage {
  items: Term[];
  total: number;
  limit: number;
  offset: number;
  next_offset?: number | null;
}

/** One calibration run of the twin: parameters with intervals, data provenance and split, validation, validity envelope and state. */
export interface TwinModel {
  model_id: string;
  state: "uncalibrated" | "calibrated" | "validated" | "degraded" | "unsupported";
  data_origin: "generated" | "measured";
  dataset_digest: string;
  created_at: string;
  created_by: string;
  report: Record<string, unknown>;
  heldout: Record<string, unknown> | null;
  gate?: {
    high_risk_recommendations_allowed: boolean;
    reasons: string[];
  };
}

export interface TwinModels {
  total: number;
  items: ({
    model_id: string;
    state: string;
    data_origin: string;
    dataset_digest: string;
    created_at: string;
    created_by: string;
  })[];
}

/** The reference configuration of the simulation model and which of its fields a scenario may override. */
export interface TwinReference {
  model_version: string;
  /** The simulation model's configuration; sections not listed here are open objects. */
  config: {
    model_version: string;
    calibration: {
      status: string;
      evidence: string;
      valid_arrival_rate_rps: number[];
      valid_api_pods: number[];
    };
    api: {
      ready_pods: number;
    };
    slo: {
      accept_p95_ms: number;
      confirmation_queue_age_s: number;
      max_time_outside_fraction: number;
    };
    price_table: {
      version: string;
      currency: string;
      api_pod_hour: number;
    };
  };
  config_digest: string;
  editable: Record<string, {
    type: string;
    minimum: number;
    maximum: number;
  }>;
  editable_notes: Record<string, string>;
  editable_enums: Record<string, string[]>;
  interventions: string[];
  calibration: {
    status: string;
    evidence: string;
    valid_arrival_rate_rps: number[];
    valid_api_pods: number[];
  };
  data_label: string;
}

export interface ValidationReport {
  conforms: boolean;
  phases: string[];
  ruleset: string;
  triples_checked: number;
  inconsistencies: unknown[];
  persisted: boolean;
  violations: ({
    focus_node: string | null;
    path: string | null;
    severity: string;
    message: string;
    shape: string;
    constraint: string;
    value: unknown;
    suggested_repair: string | null;
    phase: string;
  })[];
}

export interface ValidationRequest {
  format?: "turtle" | "json-ld";
  content: string;
}

/** The declared success schema of each operation, keyed by method and path. */
export interface SuccessResponse {
  "POST /v1/aliases/lookup": AliasLookupResult;
  "GET /v1/assertions/{assertion_id}": AssertionDetail;
  "GET /v1/assertions/{assertion_id}/evidence": EvidenceBundle;
  "GET /v1/benchmarks/enterprise": BenchmarkReport;
  "GET /v1/capabilities": Capabilities;
  "POST /v1/capabilities/{name}": CapabilityResult;
  "POST /v1/cascades/simulations": CascadeSimulation;
  "GET /v1/cascades/simulations/records": KeptCascadeSimulations;
  "POST /v1/cascades/simulations/records": KeptCascadeSimulation;
  "GET /v1/cascades/simulations/records/{simulation_id}": KeptCascadeSimulation;
  "GET /v1/conflicts/{conflict_id}": Conflict;
  "POST /v1/conflicts/{conflict_id}/decisions": Conflict;
  "GET /v1/decisions/{decision_id}": Decision;
  "GET /v1/drift": Drift;
  "GET /v1/experiments": ExperimentList;
  "POST /v1/experiments": Experiment;
  "GET /v1/experiments/{experiment_id}": Experiment;
  "GET /v1/experiments/{experiment_id}/bundle": ExperimentBundle;
  "POST /v1/experiments/{experiment_id}/cancel": Experiment;
  "POST /v1/experiments/{experiment_id}/replay": ExperimentReplay;
  "GET /v1/explanations/replica-rejection": Explanation;
  "GET /v1/findings/external": ExternalFindings;
  "POST /v1/findings/external": ExternalFindingsImport;
  "GET /v1/findings/structural": StructuralFindings;
  "POST /v1/findings/structural/scans": StructuralScan;
  "GET /v1/findings/structural/suppressions": StructuralSuppressions;
  "POST /v1/findings/structural/suppressions": StructuralSuppression;
  "GET /v1/findings/structural/{finding_id}": StructuralFinding;
  "POST /v1/findings/structural/{finding_id}/triage": StructuralFinding;
  "POST /v1/forecasts": Forecast;
  "GET /v1/forecasts/evaluation": ForecastEvaluation;
  "GET /v1/governance": Governance;
  "PUT /v1/governance": GovernanceSettings;
  "GET /v1/governance/audit": AuditTrail;
  "GET /v1/governance/audit/integrity": AuditIntegrity;
  "POST /v1/graph/analytics": GraphAnalytics;
  "GET /v1/graph/impact": Impact;
  "GET /v1/graph/neighborhood": Neighborhood;
  "GET /v1/graph/path": GraphPath;
  "GET /v1/health": Health;
  "GET /v1/incidents": Incidents;
  "POST /v1/incidents": Incident;
  "GET /v1/incidents/{incident_id}": Incident;
  "POST /v1/ingest/cloudevents": EventBatchResult;
  "POST /v1/ingest/events": EventBatchResult;
  "GET /v1/ingest/health": IngestHealth;
  "POST /v1/ingestions": IngestionResult;
  "GET /v1/integrations": Integrations;
  "GET /v1/integrations/equations": EquationPage;
  "POST /v1/integrations/equations": EquationProposal;
  "POST /v1/integrations/equations/{proposal_id}/review": EquationProposal;
  "GET /v1/me": Identity;
  "GET /v1/ontology/mappings": Mappings;
  "GET /v1/ontology/modules": Modules;
  "GET /v1/ontology/terms": TermPage;
  "POST /v1/plans/compare": Experiment;
  "POST /v1/plans/resources": ResourcePlan;
  "GET /v1/plans/resources/records": KeptResourcePlans;
  "POST /v1/plans/resources/records": KeptResourcePlan;
  "GET /v1/plans/resources/records/{plan_id}": KeptResourcePlan;
  "POST /v1/posture/evaluations": PostureEvaluation;
  "GET /v1/posture/evaluations/records": PostureRecords;
  "POST /v1/posture/evaluations/records": PostureRecord;
  "GET /v1/posture/evaluations/records/{evaluation_id}": PostureRecord;
  "GET /v1/posture/exceptions": PostureExceptions;
  "POST /v1/posture/exceptions": PostureExceptionRecord;
  "GET /v1/posture/rules": PostureRules;
  "GET /v1/proposals": ProposalList;
  "POST /v1/proposals": Proposal;
  "GET /v1/proposals/{proposal_id}": Proposal;
  "POST /v1/proposals/{proposal_id}/cancel": Proposal;
  "POST /v1/proposals/{proposal_id}/execute": Proposal;
  "POST /v1/proposals/{proposal_id}/resume": Proposal;
  "POST /v1/proposals/{proposal_id}/review": Proposal;
  "GET /v1/quality": Quality;
  "GET /v1/questions": QuestionList;
  "GET /v1/questions/{number}": QuestionAnswer | QuestionJob;
  "GET /v1/resources": ResourceList;
  "GET /v1/resources/{resource_id}": ResourceDetail;
  "GET /v1/runbooks": RunbookCatalog;
  "GET /v1/scenarios": ScenarioPage;
  "POST /v1/scenarios": Scenario;
  "GET /v1/scenarios/{scenario_id}": Scenario;
  "POST /v1/simulated-environment/{target_uid}/inject": SimulatedTarget;
  "GET /v1/snapshots": SnapshotPage;
  "POST /v1/snapshots": Snapshot;
  "GET /v1/snapshots/diff": Diff;
  "GET /v1/time": Clock;
  "POST /v1/twin/calibrations": TwinModel;
  "GET /v1/twin/models": TwinModels;
  "GET /v1/twin/models/{model_id}": TwinModel;
  "GET /v1/twin/reference": TwinReference;
  "POST /v1/validation": ValidationReport;
}
