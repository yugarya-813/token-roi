import { useEffect, useState } from "react";

export type VerdictT = {
  color: "green" | "yellow" | "red"; label: string; sentence: string;
  extra_tokens: number; extra_cost: number; extra_right_per_100: number;
  cost_per_extra_right: number | null; tokens_per_extra_right: number | null;
};
export type ConfigStat = { level: string; reasoning: boolean; n: number; right: number; accuracy: number | null;
  avg_tokens: number | null; avg_est_usd: number | null; avg_scan_mb: number | null };
export type SampleConfig = { level: string; reasoning: boolean; tokens: number; est_usd: number; correct: boolean;
  chance_right: number; chance_n: number; verdict: VerdictT | null };
export type Summary = {
  generated_at: string; model: string; runs_logged: number; runs_total: number; questions_logged: number;
  value_of_right_answer: number; estimate_note: string; by_config: ConfigStat[];
  /** Results on questions/unseen.csv: questions written after the grid, never used in training. */
  unseen?: { questions_logged: number; questions_total: number; runs_logged: number; runs_total: number;
    by_config: ConfigStat[] } | null;
  sample: { id: string; question: string; difficulty: string; baseline: { level: string; reasoning: boolean };
    chance_right_basis: string; configs: SampleConfig[] };
};

export type Load = { state: "loading" } | { state: "missing" } | { state: "ready"; data: Summary };

let cache: Promise<Summary | null> | null = null;
function fetchSummary(): Promise<Summary | null> {
  cache ??= fetch(`${import.meta.env.BASE_URL}data/summary.json`)
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null);
  return cache;
}

/** The site reads only frontend/public/data/summary.json (written by scripts/export_dashboard.py). */
export function useSummary(): Load {
  const [load, setLoad] = useState<Load>({ state: "loading" });
  useEffect(() => {
    let live = true;
    fetchSummary().then((d) => live && setLoad(d ? { state: "ready", data: d } : { state: "missing" }));
    return () => { live = false; };
  }, []);
  return load;
}

/** est. dollars: two significant digits below a cent (matches roi/verdict.py fmt_usd). */
export function fmtUsd(x: number): string {
  if (x === 0) return "$0";
  const a = Math.abs(x), sign = x < 0 ? "-" : "";
  if (a >= 0.01) return `${sign}$${a.toFixed(2)}`;
  const digits = Math.max(2, -Math.floor(Math.log10(a)) + 1);
  return `${sign}$${a.toFixed(digits).replace(/0+$/, "")}`;
}
export const fmtInt = (n: number) => Math.round(n).toLocaleString("en-US");
export const fmtPct = (x: number) => `${Math.round(x * 100)}%`;
