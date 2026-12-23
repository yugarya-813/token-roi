import { useCallback, useEffect, useState } from "react";

/** What the router uses on this site. Stored in this browser only (localStorage); logged runs never change. */
export type Settings = { value: number; maxScanMb: number; onUnchecked: "block" | "allow" };
export const DEFAULTS: Settings = { value: 1.0, maxScanMb: 1000, onUnchecked: "block" };
export const LIMITS = { value: [0.01, 100] as const, maxScanMb: [50, 2000] as const };
const KEY = "token-roi.settings";
const EVENT = "token-roi:settings";

const clamp = (x: number, [lo, hi]: readonly [number, number]) => Math.min(hi, Math.max(lo, x));

export function sanitize(s: Partial<Settings> | null | undefined): Settings {
  const v = Number(s?.value), m = Number(s?.maxScanMb);
  return {
    value: Number.isFinite(v) && v > 0 ? clamp(v, LIMITS.value) : DEFAULTS.value,
    maxScanMb: Number.isFinite(m) && m > 0 ? clamp(m, LIMITS.maxScanMb) : DEFAULTS.maxScanMb,
    onUnchecked: s?.onUnchecked === "allow" ? "allow" : "block",
  };
}

export function readSettings(): Settings {
  try { return sanitize(JSON.parse(localStorage.getItem(KEY) ?? "null")); } catch { return DEFAULTS; }
}

/** null = back to the defaults. */
export function writeSettings(s: Settings | null) {
  try {
    if (s === null) localStorage.setItem(KEY, JSON.stringify(DEFAULTS));
    else localStorage.setItem(KEY, JSON.stringify(sanitize(s)));
  } catch { /* private mode: settings last for this page only */ }
  window.dispatchEvent(new Event(EVENT));
}

export function useSettings(): [Settings, (s: Settings | null) => void] {
  const [s, setS] = useState<Settings>(readSettings);
  useEffect(() => {
    const on = () => setS(readSettings());
    window.addEventListener(EVENT, on);
    window.addEventListener("storage", on);
    return () => { window.removeEventListener(EVENT, on); window.removeEventListener("storage", on); };
  }, []);
  const set = useCallback((n: Settings | null) => { writeSettings(n); setS(n === null ? DEFAULTS : sanitize(n)); }, []);
  return [s, set];
}

export const limitBytes = (s: Settings) => Math.round(s.maxScanMb * 1e6);
