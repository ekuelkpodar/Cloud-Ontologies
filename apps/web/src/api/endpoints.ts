// Typed API functions: one per endpoint. Views import from here, never call fetch directly.
// Adding a phase-2 endpoint = add its response type in types.ts and one function below.
import { request } from "./client";
import type * as T from "./types";
import type * as O from "./opsTypes";
import type * as G from "./generated";

export interface Times { valid_at: string | null; known_at: string | null }
const t = (times: Times) => ({ valid_at: times.valid_at, known_at: times.known_at });

export const getHealth = () => request<T.Health>("/v1/health", { auth: false });
export const getMe = () => request<T.Me>("/v1/me");
export const getTime = () => request<T.TimeInfo>("/v1/time");

/** Paths in the OpenAPI document; used to detect which optional backends this build has. */
export const getApiPaths = async (): Promise<string[]> =>
  Object.keys((await request<{ paths: Record<string, unknown> }>("/v1/openapi.json", { auth: false })).paths ?? {});

export const searchTerms = (p: { q: string; kind: string; limit: number; offset: number }) =>
  request<T.Page<T.Term>>("/v1/ontology/terms", { params: { q: p.q, kind: p.kind || null, limit: p.limit, offset: p.offset } });
export const getModules = () => request<T.Modules>("/v1/ontology/modules");
export const validatePayload = (content: string) =>
  request<T.ValidationReport>("/v1/validation", { method: "POST", body: { format: "turtle", content } });

export interface ResourceFilter { provider?: string; type?: string; owner?: string; evidence?: string; q?: string; scope?: string }
export const listResources = (f: ResourceFilter, times: Times, limit: number, offset: number) =>
  request<T.ResourcePage>("/v1/resources", { params: { ...f, ...t(times), limit, offset } });
export const getResource = (id: string, times: Times) =>
  request<T.ResourceDetail>(`/v1/resources/${encodeURIComponent(id)}`, { params: t(times) });

export const getNeighborhood = (center: string, depth: number, times: Times, direction = "both") =>
  request<T.Neighborhood>("/v1/graph/neighborhood", { params: { center, depth, direction, ...t(times) } });
export const getImpact = (unavailable: string[], times: Times) =>
  request<T.Impact>("/v1/graph/impact", { params: { unavailable, ...t(times) } });

export const getAssertion = (id: string) => request<T.AssertionDetail>(`/v1/assertions/${encodeURIComponent(id)}`);
export const getEvidenceBundle = (id: string) => request<T.EvidenceBundle>(`/v1/assertions/${encodeURIComponent(id)}/evidence`);

export const getDiff = (from: T.TimePoint, to: T.TimePoint) =>
  request<T.Diff>("/v1/snapshots/diff", { params: { from_valid: from.valid_at, from_known: from.known_at, to_valid: to.valid_at, to_known: to.known_at } });

export const getPath = (source: string, target: string, times: Times) =>
  request<T.GraphPath>("/v1/graph/path", { params: { source, target, ...t(times) } });
export const decideConflict = (id: number, body: { decision: "prefer" | "both-valid" | "reopen"; rationale: string; preferred_assertion?: string }) =>
  request<Record<string, unknown>>(`/v1/conflicts/${id}/decisions`, { method: "POST", body });
export const getQuality = () => request<T.Quality>("/v1/quality");
export const getDrift = (times: Times) => request<T.Drift>("/v1/drift", { params: t(times) });
export const getQuestion = <A,>(n: number, params?: Record<string, string | number | null | undefined>) =>
  request<T.QuestionAnswer<A>>(`/v1/questions/${n}`, { params });
export const listQuestions = () => request<{ items: { id: number; question: string }[] }>("/v1/questions");
export const listIntegrations = () => request<T.Integrations>("/v1/integrations");
export const listCapabilities = () => request<T.Capabilities>("/v1/capabilities");
export const callCapability = (name: string, args: Record<string, unknown>) =>
  request<Record<string, unknown>>(`/v1/capabilities/${encodeURIComponent(name)}`, { method: "POST", body: { arguments: args } });

// ---------------------------------------------------------------- phase 2: twin, simulation, governance

export const createSnapshot = (name: string) => request<O.Snapshot>("/v1/snapshots", { method: "POST", body: { name } });
export const getTwinReference = () => request<O.TwinReference>("/v1/twin/reference");
export const listScenarios = () => request<{ items: O.ScenarioRow[] }>("/v1/scenarios");
export const getScenario = (id: string) => request<O.Scenario>(`/v1/scenarios/${encodeURIComponent(id)}`);
export const createScenario = (body: { name: string; snapshot_id?: string; parent_id?: string; overrides?: Record<string, unknown>; interventions?: O.Intervention[] }) =>
  request<O.Scenario>("/v1/scenarios", { method: "POST", body });
/** A scenario forked from a snapshot taken at the server's "now". Writes no observed state. */
export const createBaselineScenario = async (name: string) => createScenario({ name, snapshot_id: (await createSnapshot(name)).snapshot_id });

export const postForecast = (horizon_s: number) => request<O.Forecast>("/v1/forecasts", { method: "POST", body: { horizon_s } });
export const getForecastEvaluation = () => request<O.ForecastEvaluation>("/v1/forecasts/evaluation");

export interface ExperimentRequest { scenario_id: string; kind: O.Job["kind"]; controller?: string; seed?: number; seeds?: number[]; overrides?: Record<string, unknown> }
export const createExperiment = <R,>(body: ExperimentRequest) => request<O.Job<R>>("/v1/experiments", { method: "POST", body });
export const getExperiment = <R,>(id: string, series: boolean) => request<O.Job<R>>(`/v1/experiments/${encodeURIComponent(id)}`, { params: { series } });
export const listExperiments = () => request<{ items: O.JobRow[] }>("/v1/experiments");
export const cancelExperiment = (id: string) => request<unknown>(`/v1/experiments/${encodeURIComponent(id)}/cancel`, { method: "POST" });
export const replayExperiment = (id: string) => request<O.Replay>(`/v1/experiments/${encodeURIComponent(id)}/replay`, { method: "POST" });
/** Returns the job at once (wait_seconds 0); poll it with getExperiment. */
export const comparePlans = (scenario_id: string, seeds: number[]) =>
  request<O.Job<O.PlanResult>>("/v1/plans/compare", { method: "POST", body: { scenario_id, seeds, wait_seconds: 0 } });
export const explainReplicas = (scenario_id: string, replicas: number, workers_known: boolean) =>
  request<O.ReplicaExplanation>("/v1/explanations/replica-rejection", { params: { scenario_id, replicas, workers_known } });

export const getGovernance = () => request<O.Governance>("/v1/governance");
export const putGovernance = (body: { mode?: string; kill_switch?: boolean }) => request<O.GovSettings>("/v1/governance", { method: "PUT", body });
export const listProposals = () => request<{ items: O.ProposalRow[] }>("/v1/proposals");
export const getProposal = (id: string) => request<O.Proposal>(`/v1/proposals/${encodeURIComponent(id)}`);
export const createProposal = (body: { scenario_id: string; experiment_id: string; to: number }, idempotencyKey: string) =>
  request<O.Proposal>("/v1/proposals", { method: "POST", body, idempotencyKey });
export const reviewProposal = (id: string, decision: "approve" | "reject", digest: string) =>
  request<O.Proposal>(`/v1/proposals/${encodeURIComponent(id)}/review`, { method: "POST", body: { decision, digest } });
export const executeProposal = (id: string, idempotencyKey: string) =>
  request<O.Proposal>(`/v1/proposals/${encodeURIComponent(id)}/execute`, { method: "POST", idempotencyKey });
export const resumeProposal = (id: string) => request<O.Proposal>(`/v1/proposals/${encodeURIComponent(id)}/resume`, { method: "POST" });
export const cancelProposal = (id: string) => request<O.Proposal>(`/v1/proposals/${encodeURIComponent(id)}/cancel`, { method: "POST" });
export const getDecision = (id: string) => request<O.Decision>(`/v1/decisions/${encodeURIComponent(id)}`);
export const injectSimulated = (targetUid: string, body: { fault?: Record<string, unknown>; redeploy?: boolean }) =>
  request<O.SimTarget>(`/v1/simulated-environment/${encodeURIComponent(targetUid)}/inject`, { method: "POST", body });

// ---- enterprise views: posture, structural findings, incidents and runbooks (types generated from the API contract)
export const evaluatePosture = (times: Times) => request<G.PostureEvaluation>("/v1/posture/evaluations", { method: "POST", body: { limit: 500, ...t(times) } });
export const listExternalFindings = () => request<G.ExternalFindings>("/v1/findings/external");
export const listStructuralFindings = () => request<G.StructuralFindings>("/v1/findings/structural", { params: { include_suppressed: true } });
export const listSuppressions = () => request<G.StructuralSuppressions>("/v1/findings/structural/suppressions");
export const addSuppression = (detector: string, reason: string, expiresAt: string, subject = "*") =>
  request<G.StructuralSuppression>("/v1/findings/structural/suppressions", { method: "POST", body: { detector, subject, reason, expires_at: expiresAt } });
/** `history`: earlier recorded times, oldest first. They give the usual amount of change and let a slow build-up be seen. */
export const scanStructure = (baseline: string, times: Times, history: string[] = []) =>
  request<G.StructuralScan>("/v1/findings/structural/scans", { method: "POST", body: { baseline_valid_at: baseline, history_valid_at: history, ...t(times) } });
export const listIncidents = () => request<G.Incidents>("/v1/incidents");
export const getRunbooks = () => request<G.RunbookCatalog>("/v1/runbooks");
export const simulateCascade = (node: string, horizonS: number, times: Times) =>
  request<G.CascadeSimulation>("/v1/cascades/simulations", { method: "POST", body: { scenario: { shocks: [{ node }], horizon_s: horizonS }, criticality: true, ...t(times) } });
export const simulateOwnCascade = (model: Record<string, unknown>, scenario: Record<string, unknown>, interventions: unknown[] = []) =>
  request<G.CascadeSimulation>("/v1/cascades/simulations", { method: "POST", body: { model, scenario, interventions } });
export const keepOwnCascade = (model: Record<string, unknown>, scenario: Record<string, unknown>, interventions: unknown[] = []) =>
  request<G.KeptCascadeSimulation>("/v1/cascades/simulations/records", { method: "POST", body: { model, scenario, interventions } });
export const keepCascade = (node: string, horizonS: number, times: Times) =>
  request<G.KeptCascadeSimulation>("/v1/cascades/simulations/records", { method: "POST", body: { scenario: { shocks: [{ node }], horizon_s: horizonS }, criticality: true, ...t(times) } });
export const listKeptCascades = () => request<G.KeptCascadeSimulations>("/v1/cascades/simulations/records");
export const triageFinding = (id: string, state: "acknowledged" | "dismissed" | "open", note?: string) =>
  request<G.StructuralFinding>(`/v1/findings/structural/${encodeURIComponent(id)}/triage`, { method: "POST", body: note ? { state, note } : { state } });
export const rateFinding = (id: string, state: string, feedback: "useful" | "not_useful") =>
  request<G.StructuralFinding>(`/v1/findings/structural/${encodeURIComponent(id)}/triage`, { method: "POST", body: { state, feedback } });
export const reportIncident = (serviceId: string, startedAt: string, symptoms: string[], baseline: string | null) =>
  request<G.Incident>("/v1/incidents", { method: "POST", body: { service_id: serviceId, started_at: startedAt, symptoms, baseline_valid_at: baseline } });
export const getIngestHealth = () => request<G.IngestHealth>("/v1/ingest/health");
export const listTwinModels = () => request<G.TwinModels>("/v1/twin/models");
export const graphAnalytics = <R,>(query: string, times: Times) =>
  request<R>("/v1/graph/analytics", { method: "POST", body: { query, ...t(times) } });
export const addPostureException = (ruleId: string, resourceId: string, owner: string, justification: string, expiresAt: string) =>
  request<Record<string, unknown>>("/v1/posture/exceptions", { method: "POST", body: { rule_id: ruleId, resource_id: resourceId, owner, justification, expires_at: expiresAt } });
export const planResources = (problem: Record<string, unknown>, concerns?: string[]) =>
  request<G.ResourcePlan>("/v1/plans/resources", { method: "POST", body: { problem, time_budget_s: 5, ...(concerns && concerns.length ? { concerns } : {}) } });
export const keepResourcePlan = (problem: Record<string, unknown>) =>
  request<G.KeptResourcePlan>("/v1/plans/resources/records", { method: "POST", body: { problem, time_budget_s: 5 } });
export const listKeptResourcePlans = () => request<G.KeptResourcePlans>("/v1/plans/resources/records");
export const getEnterpriseBenchmarks = () => request<G.BenchmarkReport>("/v1/benchmarks/enterprise");
export const calibrateTwin = (dataset: Record<string, unknown>) =>
  request<G.TwinModel>("/v1/twin/calibrations", { method: "POST", body: { dataset } });
export const recordPosture = (times: Times) => request<G.PostureRecord>("/v1/posture/evaluations/records", { method: "POST", body: { ...t(times) } });
export const listPostureRecords = () => request<G.PostureRecords>("/v1/posture/evaluations/records");
export const getAuditTrail = () => request<G.AuditTrail>("/v1/governance/audit", { params: { limit: 20 } });
export const getAuditIntegrity = (checkpoint?: { row: number; hash: string }) =>
  request<G.AuditIntegrity>("/v1/governance/audit/integrity", checkpoint ? { params: { checkpoint_row: checkpoint.row, checkpoint_hash: checkpoint.hash } } : {});
