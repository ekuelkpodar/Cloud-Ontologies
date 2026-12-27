// Light or dark theme. The first visit follows the system setting; a choice made with the toggle is remembered in this
// browser only (localStorage) and never sent anywhere.
import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark";
const KEY = "aci-theme";
const listeners = new Set<() => void>();

function stored(): Theme | null {
  try {
    const value = window.localStorage.getItem(KEY);
    return value === "light" || value === "dark" ? value : null;
  } catch {
    return null; // storage can be blocked; the system setting still applies
  }
}

function system(): Theme {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function currentTheme(): Theme {
  return (document.documentElement.dataset.theme as Theme | undefined) ?? "light";
}

function apply(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  listeners.forEach((notify) => notify());
}

/** Call once before the first render, so the page never flashes the wrong theme. */
export function initTheme() {
  apply(stored() ?? system());
  window.matchMedia?.("(prefers-color-scheme: dark)").addEventListener?.("change", () => {
    if (!stored()) apply(system());
  });
}

export function setTheme(theme: Theme) {
  try {
    window.localStorage.setItem(KEY, theme);
  } catch {
    // not remembered, still applied
  }
  apply(theme);
}

export function useTheme(): Theme {
  return useSyncExternalStore((notify) => {
    listeners.add(notify);
    return () => listeners.delete(notify);
  }, currentTheme);
}

/** A colour token of the active theme, for drawing code that cannot use CSS variables (the graph canvas). */
export function token(name: string, fallback: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}
