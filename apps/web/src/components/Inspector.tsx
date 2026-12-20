// App-level drawers for a resource or a claim. Any view can call openResource / openClaim;
// drawers stack (a claim opened from a resource drawer sits on top; Esc closes the top one).
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { Drawer } from "./Drawer";
import { ResourcePanel } from "./ResourcePanel";
import { ClaimPanel } from "./ClaimPanel";
import { useSession } from "../session";

type Entry = { type: "resource" | "claim"; id: string };
interface InspectorApi { openResource: (id: string) => void; openClaim: (id: string) => void; closeAll: () => void }

const Ctx = createContext<InspectorApi | null>(null);

export function InspectorProvider({ children }: { children: ReactNode }) {
  const [stack, setStack] = useState<Entry[]>([]);
  const { token } = useSession();
  const push = useCallback((entry: Entry) => setStack((s) => (s.some((e) => e.type === entry.type && e.id === entry.id) ? s : [...s, entry])), []);
  const openResource = useCallback((id: string) => push({ type: "resource", id }), [push]);
  const openClaim = useCallback((id: string) => push({ type: "claim", id }), [push]);
  const closeAll = useCallback(() => setStack([]), []);
  useEffect(() => setStack([]), [token]); // ids belong to one tenant: never carry a drawer across identities

  return (
    <Ctx.Provider value={{ openResource, openClaim, closeAll }}>
      {children}
      {stack.map((entry, i) => (
        <Drawer key={`${entry.type}:${entry.id}`} title={entry.type === "resource" ? "Resource details" : "Claim inspector"} onClose={() => setStack((s) => s.slice(0, i))}>
          {entry.type === "resource" ? <ResourcePanel id={entry.id} /> : <ClaimPanel id={entry.id} />}
        </Drawer>
      ))}
    </Ctx.Provider>
  );
}

export function useInspector(): InspectorApi {
  const api = useContext(Ctx);
  if (!api) throw new Error("useInspector outside InspectorProvider");
  return api;
}

export function ClaimButton({ id, label = "Inspect claim" }: { id: string; label?: string }) {
  const { openClaim } = useInspector();
  return (
    <button type="button" className="btn small" onClick={() => openClaim(id)} title={`Claim ${id}`}>
      {label}
    </button>
  );
}

export function ResourceButton({ id, label }: { id: string; label: string }) {
  const { openResource } = useInspector();
  return (
    <button type="button" className="linklike" onClick={() => openResource(id)}>
      {label}
    </button>
  );
}
