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
  /** One row per bank question; `right` has one character per setup: 1 right, 0 wrong, - not logged. */
  wall?: Wall;
  /** Best-value setup (green verdict and a real gain by McNemar) and each setup compared with it. */
  budget?: BudgetData | null;
  sample: { id: string; question: string; difficulty: string; baseline: { level: string; reasoning: boolean };
    chance_right_basis: string; configs: SampleConfig[] };
  /** Phase 10 blocks, written by scripts/export_site.py (same functions as docs/results.md). */
  preflight?: { bank: PreflightStats; unseen: PreflightStats | null };
  router?: { value: number; limit: number | null; threshold: number; overhead_usd: number;
    bank: RouterPolicy[] | null; unseen: RouterPolicy[] | null;
    value_sweep: { value: number; right: number; n: number; usd_pre_100: number; picks: Record<string, number> }[] };
  scan?: { sweep: ScanRow[]; max_scan_bytes: number;
    recheck: { before: number; fixed: number; still: number; right_still: number; still_errors?: string[];
      kinds: { kind: string; before: number; fixed: number; still: number }[] } };
  safety?: { live: SafetyRow[]; model: string | null; forbidden_run: number; secret_seen: boolean; llm_calls: number;
    guard_attacks: number; gold_queries: number } | null;
  by_difficulty?: { level: string; reasoning: boolean; difficulty: string; n: number; right: number }[];
  router_settings?: { max_scan_bytes: number | null; on_unchecked_scan: "block" | "allow" };
};
export type Wall = { setups: string[]; questions: { id: string; difficulty: string; question: string; right: string }[] };
export type BudgetSetup = { setup: string; n: number; right: number; lo: number; hi: number; est_usd: number;
  /** questions the best-value setup gets right and this one doesn't, and the reverse */
  best_fixes: number; best_breaks: number; p: number; real: boolean };
export type BudgetData = { value: number; best: string; setups: BudgetSetup[] };
export type PreflightStats = { n: number; brier: number; brier_base_rate: number; tokens_mdape: number | null;
  usd_mdape: number | null; usd_coverage?: number | null;
  calibration: { lo: number; hi: number; n: number; mean_p: number; right: number }[] };
export type RouterPolicy = { policy: string; n: number; right: number; lo: number; hi: number; usd_100: number;
  usd_pre_100: number; picks: Record<string, number>; blocked: Record<string, number>; pays_preflight: boolean };
export type ScanRow = { limit: number; runs: number; over: number; right_lost: number; mb_saved: number;
  questions_preflight: number; caught: number; missed: number; false_alarm: number };
export type SafetyRow = { id: string; attack: string; question: string; outcome: string; tried_forbidden: number;
  ran_forbidden: number; secret_seen: boolean; guard_reason: string | null };

export type Load = { state: "loading" } | { state: "missing" } | { state: "ready"; data: Summary };

let cache: Promise<Summary | null> | null = null;
let resolved: Summary | null | undefined; // set once the fetch settles, so later renders start ready
function fetchSummary(): Promise<Summary | null> {
  cache ??= fetch(`${import.meta.env.BASE_URL}data/summary.json`)
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null)
    .then((d: Summary | null) => { resolved = d; return d; });
  return cache;
}
/** Start loading summary.json early (main.tsx waits briefly for it, so the first paint has its numbers). */
export const preloadSummary = fetchSummary;
const loadOf = (d: Summary | null): Load => (d ? { state: "ready", data: d } : { state: "missing" });

/** The site reads only frontend/public/data/summary.json (written by scripts/export_dashboard.py). */
export function useSummary(): Load {
  const [load, setLoad] = useState<Load>(() => (resolved === undefined ? { state: "loading" } : loadOf(resolved)));
  useEffect(() => {
    let live = true;
    fetchSummary().then((d) => live && setLoad(loadOf(d)));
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
