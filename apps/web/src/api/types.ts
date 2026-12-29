// Response shapes observed from the running API (never guessed). Fields the client does not
// read are left out; unknown-shaped objects stay `Record<string, unknown>` and render as text.

export type EvidenceKind = "declared" | "observed" | "inferred" | (string & {});
export type Json = Record<string, unknown>;

export interface Health { status: string; version: string; mode_default: string; live_connectors: string }
export interface Me { tenant: string; actor: string; roles: string[]; kind: string; permissions: string[]; identity_note: string }
export interface TimeInfo { now: string; clock: string; timeline_marks: string[] }

export interface Page<T> { total: number; limit: number; offset: number; items: T[]; next_offset: number | null }

export interface ProviderMapping { provider: string; native_kind: string; status: string }
export interface Term {
  iri: string; name: string; kind: "class" | "relation" | "property" | "individual"; label: string; definition: string;
  domain_number: string | null; parents: string[]; deprecated: boolean; successor: string | null; examples: string[];
  registry: Record<string, string>; provider_mappings: ProviderMapping[];
  constraints: TermConstraint[]; constrained_on: string[]; query_examples: { file: string; description: string; text: string }[];
}
export interface OntologyModule {
  number: string; iri: string; version_iri: string; title: string; depth: string; competency_question: string;
  classes: string[]; relations: string[];
}
export interface TermConstraint {
  shape: string; path: string | null; min_count: number | null; max_count: number | null; datatype: string | null; class: string | null;
  node_kind: string | null; one_of: string[] | null; min_inclusive: number | null; max_inclusive: number | null; less_than: string | null;
  message: string | null; suggested_repair: string | null;
}
export interface Modules {
  version: string; modules: OntologyModule[]; deprecations: { term: string; successor: string | null }[];
  changes: { version: string; date: string | null; entries: string[] }[]; constraint_note: string;
}

export interface Violation {
  focus_node: string | null; path: string | null; severity: string; message: string; shape: string; constraint: string;
  value: unknown; suggested_repair: string | null; phase: string;
}
export interface ValidationReport {
  conforms: boolean; phases: string[]; ruleset: string; triples_checked: number; violations: Violation[];
  inconsistencies: unknown[]; persisted: boolean;
}

export interface SourceRef { source: string; assertion_id: string; evidence_kind: EvidenceKind; valid_from: string; recorded_from: string }
export interface Resource {
  id: string; class: string; family: string; provider: string; native_kind: string; origin: string; present: boolean; label: string;
  attributes: Json; sources: SourceRef[];
}
export interface ResourceRow extends Resource { owner: { status: string; id: string | null; label: string | null }; scopes: { id: string; label: string }[] }
export interface ResourcePage extends Page<ResourceRow> { valid_at: string; known_at: string }

export interface Edge {
  assertion_id: string; kind: string; subject: string; predicate: string; object: string; subject_label: string; object_label: string;
  valid_from: string; valid_to: string | null; recorded_from: string; recorded_to: string | null; evidence_kind: EvidenceKind;
  origin: string; source: string; confidence: number | null; details: Json;
}
export interface Owner { status: string; owner: string | null; label: string | null; assertions: Edge[] }
export interface Dependency {
  provider: string; condition: string; strength: string; contested: boolean; claimed_strengths: Record<string, string>;
  fallback: string | null; capacity_condition: string | null; assertions: string[]; provider_label: string; fallback_label: string | null;
}
export interface HistoryRow {
  assertion_id: string; kind: string; predicate: string; object: string | null; object_label: string | null; subject: string;
  valid_from: string; valid_to: string | null; recorded_from: string; recorded_to: string | null; evidence_kind: EvidenceKind;
  source: string; details: Json | null;
}
export interface MetricSeries { series_id: string; name: string; unit: string; origin: string }
export interface ResourceDetail {
  valid_at: string; known_at: string; resource: Resource & { merged_ids?: string[] };
  /** Present only when identity records were merged into this one. */
  merged?: { requested: string; resolved_to: string; members: string[] };
  provenance: { provider: string; native_kind: string; source_scope: string | null; origin: string; native_id: string };
  owner: Owner; relationships: { outgoing: Edge[]; incoming: Edge[] }; dependencies: Dependency[];
  freshness: { as_of: string; stale_after_seconds: number; note: string; sources: { source: string; last_reported_at: string; age_seconds: number; stale: boolean }[] };
  metric_series: MetricSeries[]; history: HistoryRow[];
}

export interface Neighborhood {
  tenant: string; valid_at: string; known_at: string; nodes: Resource[]; edges: Edge[];
  unresolved: { assertion_id: string; predicate: string; missing: string }[]; center: string; requested?: string; depth: number; owner: Owner; truncated: boolean; direction: string;
}

export interface Supporter {
  entity: string; label: string; function: string | null; state: string; reasons: string[]; evidence: string[];
  contested: { provider: string; claimed_strengths: Record<string, string> }[]; supports_assertion: string;
}
export interface Impact {
  valid_at: string; known_at: string; unavailable: { id: string; label: string }[];
  capabilities: { capability: string; label: string; state: string; supporters: Supporter[] }[]; limitations: string[];
}

export interface Interval { valid_from: string; valid_to: string | null; recorded_from: string; recorded_to: string | null }
export interface LineageRow extends Interval { assertion_id: string; object_id: string | null; object_label: string | null; evidence_kind: EvidenceKind; source: string; event_seq: number }
export interface EvidenceEvent {
  seq: number; source: string; event_id: string; operation: string; observed_at: string; received_at: string;
  correlation_id: string | null; causation_id: string | null; content_hash: string;
}
export interface Conflict { id: number; assertion_a: string; assertion_b: string; reason: string; detected_at: string; resolution: string | null; resolved_by?: string | null; resolved_at?: string | null }
export interface AssertionDetail {
  assertion_id: string; kind: string; predicate: string; subject: string; subject_label: string; object: string | null;
  object_label: string | null; evidence_kind: EvidenceKind; origin: string; source: string; confidence: number | null; details: Json;
  versions: Interval[]; evidence: EvidenceEvent | null; claim_lineage: LineageRow[]; conflicts: Conflict[];
  derivation: { rule: string | null; rule_version: string | null; premises: string[]; premises_currently_believed: Record<string, boolean> } | null;
  explanation: string[];
}
export interface EvidenceBundle { contract: string; contract_version: string; generated_at: string; data_label: string; bundle_digest: string }

export interface TimePoint { valid_at: string; known_at: string }
export interface ResourceChange {
  change: "added" | "removed" | "updated"; what: "resource"; reason: string; id: string; label: string; class: string;
  fields?: Record<string, { from: unknown; to: unknown }>;
}
export type RelationshipChange = Edge & { change: "added" | "removed"; what: "relationship"; reason: string };
export type Change = ResourceChange | RelationshipChange;
export interface Diff { from: TimePoint; to: TimePoint; summary: Record<string, number>; changes: Change[]; limitations: string[] }

export interface SourceScan {
  source: string; scope: string; native_kind: string; scan_id: string; status: string; started_at: string | null;
  finished_at: string | null; last_complete_at: string | null; records: number | null; detail: string | null; age_seconds: number | null; stale: boolean;
}
export interface Freshness {
  series_id: string; resource_id: string; resource_label: string; name: string; unit: string; last_point_at: string | null;
  age_seconds: number | null; stale: boolean;
}
export interface MapperCoverage { pack: string; version: string; provider: string; native_kind: string; family: string; canonical_class: string; status: string }
export interface ModelValidation {
  twin: { model_version: string; calibration_status: string; calibration_evidence: string; valid_arrival_rate_rps: number[]; valid_api_pods: number[]; validated_against_a_real_system: boolean };
  note: string;
  forecast: { available: false; reason: string } | {
    available: true; model_revision: string; points: number; origin: string | null;
    horizons: { horizon_s: number; selected_on_validation: string | null; test_wape: number | null; last_value_test_wape: number | null;
      beats_last_value: boolean | null; interval_nominal: number | null; interval_test_coverage: number | null; test_points: number }[];
    tree_model: { model: string; trained: boolean; status: string; reason: string };
  };
}
export interface Quality {
  as_of: string; sources: SourceScan[]; source_summary: Record<string, number>; source_stale_after_seconds: number; stale_sources: string[];
  name_reuse: { name: string; native_kind: string; class: string; namespace: string | null; earlier: string; earlier_ended_at: string; later: string; later_began_at: string; note: string }[];
  unmapped_kinds: { source: string; native_kind: string; seen: number; last_seen_at: string }[];
  quarantine: { source: string; stage: string; reason: string; count: number; last_at: string }[];
  conflicts: (Conflict & { subject: string; subject_label: string })[];
  event_id_conflicts: number; unresolved_references: { assertion_id: string; predicate: string; missing: string }[];
  metric_freshness: Freshness[];
  projection: { projection: string; checkpoint: number; head: number; pending: number; oldest_pending_created_at: string | null; consistent: boolean };
  mapper_coverage: MapperCoverage[]; live_connectors: { status: string; note: string };
  model_validation: ModelValidation;
  counts: Record<string, number>; events_by_source: { source: string; events: number; first_at: string; last_at: string }[];
}

export interface QuestionAnswer<A> {
  question_id: string; question: string; answer: A; time_scope: Partial<TimePoint>; evidence: string[]; uncertainty: string; limitations: string[];
}
export interface CacheAnswer {
  cache: string; id: string; strength: string; booking_state_if_unavailable: string; can_fail_without_stopping: boolean;
  fallback: string | null; capacity_condition: string | null; capacity_condition_verified: boolean; why: string[];
}
export interface FreshnessAnswer {
  decision_scope: string; stale_after_seconds: number;
  lacking: { resource: string; id: string; problem: string; last_point_at?: string | null; age_seconds: number | null }[];
}

export interface IntegrationRow { integration: string; capability: string; status: string; live_contact?: boolean; evidence?: string; blocker?: string }
export interface Integrations { statuses: string[]; rows: IntegrationRow[] }

export interface Capability {
  name: string; role: string; description: string;
  arguments: { properties?: Record<string, unknown>; required?: string[] };
}
export interface Capabilities {
  capabilities: Capability[]; not_available: string[]; model_required: boolean; budget: { calls_per_session: number }; note: string;
}

export interface DriftField { field: string; desired: unknown; observed: unknown; status: "match" | "differs" | "not-comparable" }
export interface DriftItem {
  resource: string; resource_label: string; present: boolean; desired: string; address: string | null; plan_actions: string[];
  status: "drift" | "planned-change" | "not-comparable" | "in-sync"; fields: DriftField[]; evidence: string[]; reviewed_by: string | null;
}
export interface Drift {
  valid_at: string; known_at: string; snapshot_id: string; items: DriftItem[]; summary: Record<string, number>;
  desired_without_resource: string[]; compared_fields: string[]; limitations: string[];
}

export interface PathHop { from: string; from_label: string; to: string; to_label: string; direction: "forward" | "reverse"; statement: Edge }
export interface GraphPath {
  valid_at: string; known_at: string; source: { id: string; label: string }; target: { id: string; label: string };
  found: boolean; length: number | null; hops: PathHop[]; evidence: string[]; limitations: string[];
}
