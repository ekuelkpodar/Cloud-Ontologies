// Thin fetch wrapper. The tenant is selected ONLY by the demo bearer string; nothing in a
// request body or query chooses a tenant. Errors are RFC 7807 problem+json with a request_id.

export interface ProblemBody {
  type?: string;
  title: string;
  status: number;
  detail?: string;
  instance?: string;
  request_id?: string | null;
  errors?: { field: string; problem: string }[];
  /** Machine-readable refusal code (governance and twin endpoints). */
  code?: string;
}

export class ApiProblem extends Error {
  readonly problem: ProblemBody;
  constructor(problem: ProblemBody) {
    super(problem.title);
    this.name = "ApiProblem";
    this.problem = problem;
  }
}

let currentToken = "";
export function setToken(token: string): void {
  currentToken = token;
}

export type Params = Record<string, string | number | boolean | null | undefined | string[]>;

function queryString(params?: Params): string {
  if (!params) return "";
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => sp.append(key, v));
    else sp.append(key, String(value));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export async function request<T>(path: string, opts: { params?: Params; method?: "GET" | "POST" | "PUT"; body?: unknown; auth?: boolean; idempotencyKey?: string } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (opts.auth !== false) headers.Authorization = `Bearer ${currentToken}`;
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (opts.idempotencyKey) headers["Idempotency-Key"] = opts.idempotencyKey;
  let response: Response;
  try {
    response = await fetch(path + queryString(opts.params), {
      method: opts.method ?? "GET",
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      cache: "no-store",
    });
  } catch (cause) {
    throw new ApiProblem({ title: "Network error", status: 0, detail: `The API could not be reached (${String(cause)}).`, request_id: null });
  }
  const requestId = response.headers.get("X-Request-ID");
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    const p = (payload && typeof payload === "object" ? payload : {}) as Partial<ProblemBody>;
    throw new ApiProblem({
      ...p,
      title: typeof p.title === "string" ? p.title : `HTTP ${response.status}`,
      status: response.status,
      detail: typeof p.detail === "string" ? p.detail : "",
      request_id: p.request_id ?? requestId,
    });
  }
  if (payload === null) {
    throw new ApiProblem({ title: "Unreadable response", status: response.status, detail: "The API returned a body that is not JSON.", request_id: requestId });
  }
  return payload as T;
}
