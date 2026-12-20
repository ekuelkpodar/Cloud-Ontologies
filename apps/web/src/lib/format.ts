// Number formatting with explicit units. null/undefined render as an em dash, never as 0.
export function num(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return v.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
export const ms = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${num(v, 0)} ms`);
export const secs = (v: number | null | undefined, digits = 1) => (v === null || v === undefined ? "—" : `${num(v, digits)} s`);
export const pct = (fraction: number | null | undefined, digits = 2) => (fraction === null || fraction === undefined ? "—" : `${num(fraction * 100, digits)} %`);
export const money = (v: number | null | undefined, currency: string) => (v === null || v === undefined ? "—" : `${num(v, 3)} ${currency}`);
export const podSeconds = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${num(v, 0)} pod·s`);
export const yesNo = (v: boolean) => (v ? "yes" : "no");

export function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}
