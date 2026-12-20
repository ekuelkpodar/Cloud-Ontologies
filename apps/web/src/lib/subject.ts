import { listResources, type Times } from "../api/endpoints";
import type { ResourceRow } from "../api/types";

/**
 * The default subject of the demo story. It is chosen for DISPLAY ONLY by class + label
 * (labels are never keys); everything after this uses the opaque resource id.
 */
export async function findDefaultSubject(times: Times): Promise<ResourceRow | null> {
  // Looked up at "now" for knowledge so that an early knowledge time does not hide the subject.
  const page = await listResources({ type: "Microservice", q: "Booking" }, { valid_at: times.valid_at, known_at: null }, 50, 0);
  return page.items.find((r) => r.class === "Microservice" && r.label === "Booking API") ?? null;
}
