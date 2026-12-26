import { useEffect, useState } from "react";
import type { QuoteSetup } from "./policy";

/** One logged run of a question at one setup (replayed on the site; nothing runs in the browser). */
export type LoggedRun = { correct: boolean; answer: string | null; sql: string | null; error: string | null;
  tokens: number; est_usd: number; llm_calls: number; sql_retries: number; scan_bytes: number | null; unchecked: boolean };
export type QSetup = QuoteSetup & { tokens_range: [number, number]; run: LoggedRun };
export type Question = { id: string; set: "bank" | "unseen"; question: string; difficulty: string;
  traps: string[]; gold_answer: string | null; draft_scan_bytes: number | null; prediction: "held-out fold" | "saved model";
  setups: QSetup[] };
export type QuestionsFile = { model: string; estimate_note: string; draft_cost_usd: number; questions: Question[] };
export type QLoad = { state: "loading" } | { state: "missing" } | { state: "ready"; data: QuestionsFile };

let cache: Promise<QuestionsFile | null> | null = null;
function fetchQuestions(): Promise<QuestionsFile | null> {
  cache ??= fetch(`${import.meta.env.BASE_URL}data/questions.json`)
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null);
  return cache;
}

/** frontend/public/data/questions.json (written by scripts/export_site.py), loaded only on Ask and Results. */
export function useQuestions(): QLoad {
  const [load, setLoad] = useState<QLoad>({ state: "loading" });
  useEffect(() => {
    let live = true;
    fetchQuestions().then((d) => live && setLoad(d ? { state: "ready", data: d } : { state: "missing" }));
    return () => { live = false; };
  }, []);
  return load;
}

/** "L3-off" <-> setup, for /results?q=Q008&setup=L3-off */
export const setupSlug = (s: { level: string; reasoning: boolean }) => `${s.level}-${s.reasoning ? "on" : "off"}`;
export function findSetup(q: Question, slug: string | null): QSetup | undefined {
  return q.setups.find((s) => setupSlug(s) === slug);
}

/** "L2-off" -> "L2 reasoning off" */
export const slugName = (slug: string) => slug.replace("-", " reasoning ");

/** Show a stored JSON answer as text: "cannot_answer" -> declined, lists joined. */
export function showAnswer(a: string | null | undefined): string {
  if (a === null || a === undefined) return "no answer";
  let v: unknown = a;
  try { v = JSON.parse(a); } catch { /* plain text */ }
  if (v === null) return "no answer";
  if (v === "cannot_answer") return "declined: the data can't answer this";
  if (Array.isArray(v)) return v.join(", ");
  if (typeof v === "number") return v.toLocaleString("en-US", { maximumFractionDigits: 4 });
  return String(v);
}
