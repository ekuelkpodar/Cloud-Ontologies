// All times are UTC. datetime-local inputs carry "YYYY-MM-DDTHH:MM" which we read as UTC.

export function isoToInput(iso: string): string {
  return iso.slice(0, 16);
}

export function inputToIso(value: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$/.test(value)) return null;
  return (value.length === 16 ? `${value}:00` : value) + "Z";
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::(\d{2}))?/.exec(iso);
  if (!m) return iso;
  return `${m[1]} ${m[2]}${m[3] && m[3] !== "00" ? ":" + m[3] : ""} UTC`;
}

export function fmtClock(iso: string | null | undefined): string {
  if (!iso) return "—";
  const m = /T(\d{2}:\d{2})/.exec(iso);
  return m ? m[1] : iso;
}

export function fmtInterval(from: string, to: string | null): string {
  return `${fmtTime(from)} → ${to ? fmtTime(to) : "open"}`;
}

export function shiftIso(iso: string, minutes: number): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Date(d.getTime() + minutes * 60000).toISOString().slice(0, 19) + "Z";
}

export function fmtAge(seconds: number | null): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 120) return `${Math.round(seconds)} s`;
  if (seconds < 7200) return `${Math.round(seconds / 60)} min`;
  return `${(seconds / 3600).toFixed(1)} h`;
}
