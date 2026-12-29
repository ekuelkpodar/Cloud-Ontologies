// Shared session state: demo identity, the fixed demo clock, and the global valid/knowledge times.
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { setToken as setApiToken } from "./api/client";
import { getApiPaths, getMe, getTime, type Times } from "./api/endpoints";
import type { Me, TimeInfo } from "./api/types";
import { useAsync, type AsyncState } from "./lib/useAsync";

/** Public demo bearer strings (see packages/aci/api/auth.py). They select a synthetic tenant and role; they are not credentials. */
export const DEMO_IDENTITIES = [
  { token: "demo-freight-analyst", label: "demo-freight · analyst" },
  { token: "demo-freight-operator", label: "demo-freight · operator" },
  { token: "demo-freight-approver", label: "demo-freight · approver" },
  { token: "demo-freight-agent", label: "demo-freight · agent (automation)" },
  { token: "demo-rival-analyst", label: "demo-rival · analyst" },
  { token: "demo-rival-operator", label: "demo-rival · operator" },
] as const;

/** Optional backends, detected from the OpenAPI document of the running build. */
export const FEATURE_PATHS = { twin: "/v1/scenarios", simulation: "/v1/experiments", governance: "/v1/proposals" } as const;
export type Feature = keyof typeof FEATURE_PATHS;

interface Session {
  token: string;
  setToken: (token: string) => void;
  me: AsyncState<Me>;
  clock: AsyncState<TimeInfo>;
  apiPaths: AsyncState<string[]>;
  /** null = "now" on the server's clock */
  validAt: string | null;
  knownAt: string | null;
  setValidAt: (iso: string | null) => void;
  setKnownAt: (iso: string | null) => void;
  times: Times;
  /** Changes whenever identity or either time changes: use as an effect dependency. */
  scopeKey: string;
}

const Ctx = createContext<Session | null>(null);
const STORE = "ucio.session.v1";

function load(): { token: string; validAt: string | null; knownAt: string | null } {
  try {
    const raw = JSON.parse(window.sessionStorage.getItem(STORE) ?? "null");
    if (raw && DEMO_IDENTITIES.some((i) => i.token === raw.token)) {
      return { token: raw.token, validAt: typeof raw.validAt === "string" ? raw.validAt : null, knownAt: typeof raw.knownAt === "string" ? raw.knownAt : null };
    }
  } catch {
    /* ignore unreadable storage */
  }
  return { token: DEMO_IDENTITIES[0].token, validAt: null, knownAt: null };
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState(load);
  setApiToken(state.token); // before any child effect issues a request

  const update = useCallback((patch: Partial<typeof state>) => {
    setState((s) => {
      const next = { ...s, ...patch };
      try {
        window.sessionStorage.setItem(STORE, JSON.stringify(next));
      } catch {
        /* storage may be unavailable; state still works in memory */
      }
      return next;
    });
  }, []);

  const me = useAsync(() => getMe(), [state.token]);
  const clock = useAsync(() => getTime(), [state.token]);
  const apiPaths = useAsync(() => getApiPaths(), []);
  const times = useMemo(() => ({ valid_at: state.validAt, known_at: state.knownAt }), [state.validAt, state.knownAt]);

  const value: Session = {
    token: state.token,
    setToken: (token) => update({ token }),
    me,
    clock,
    apiPaths,
    validAt: state.validAt,
    knownAt: state.knownAt,
    setValidAt: (validAt) => update({ validAt }),
    setKnownAt: (knownAt) => update({ knownAt }),
    times,
    scopeKey: `${state.token}|${state.validAt ?? "now"}|${state.knownAt ?? "now"}`,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession(): Session {
  const s = useContext(Ctx);
  if (!s) throw new Error("useSession outside SessionProvider");
  return s;
}

/** undefined while the OpenAPI document is loading or unreadable. */
export function useFeature(feature: Feature): boolean | undefined {
  const { apiPaths } = useSession();
  return apiPaths.data ? apiPaths.data.includes(FEATURE_PATHS[feature]) : undefined;
}

/** Whether the signed-in identity holds a permission: true, false, or null while the identity is loading.
 *  It only decides what the page asks for; the server decides what is allowed. */
export function usePermission(permission: string): boolean | null {
  const { me } = useSession();
  return me.data ? me.data.permissions.includes(permission) : null;
}
