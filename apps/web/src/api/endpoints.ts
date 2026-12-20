// Typed API functions: one per endpoint. Views import from here, never call fetch directly.
// Adding a phase-2 endpoint = add its response type in types.ts and one function below.
import { request } from "./client";
import type * as T from "./types";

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

export interface ResourceFilter { provider?: string; type?: string; owner?: string; evidence?: string; q?: string }
export const listResources = (f: ResourceFilter, times: Times, limit: number, offset: number) =>
  request<T.ResourcePage>("/v1/resources", { params: { ...f, ...t(times), limit, offset } });
export const getResource = (id: string, times: Times) =>
  request<T.ResourceDetail>(`/v1/resources/${encodeURIComponent(id)}`, { params: t(times) });

export const getNeighborhood = (center: string, depth: number, times: Times) =>
  request<T.Neighborhood>("/v1/graph/neighborhood", { params: { center, depth, ...t(times) } });
export const getImpact = (unavailable: string[], times: Times) =>
  request<T.Impact>("/v1/graph/impact", { params: { unavailable, ...t(times) } });

export const getAssertion = (id: string) => request<T.AssertionDetail>(`/v1/assertions/${encodeURIComponent(id)}`);
export const getEvidenceBundle = (id: string) => request<T.EvidenceBundle>(`/v1/assertions/${encodeURIComponent(id)}/evidence`);

export const getDiff = (from: T.TimePoint, to: T.TimePoint) =>
  request<T.Diff>("/v1/snapshots/diff", { params: { from_valid: from.valid_at, from_known: from.known_at, to_valid: to.valid_at, to_known: to.known_at } });

export const getQuality = () => request<T.Quality>("/v1/quality");
export const getQuestion = <A,>(n: number) => request<T.QuestionAnswer<A>>(`/v1/questions/${n}`);
