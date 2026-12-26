import { useEffect, useState } from "react";
import { bestValue } from "./frontier";
import { pyRound, verdictOf, type QuoteSetup, type Verdict } from "./policy";

/**
 * Price quote for a question typed on the site: a port of preflight/typed.py and preflight/features.py.
 * Runs in the browser with no request but the model file, estimator.json (scripts/export_estimator.py).
 * tests/estimator.test.ts checks every number against Python on all 120 logged questions and more.
 * Dollar figures are ESTIMATES (tokens x public paid price).
 */

/** Longer text gets no price. Same as max_chars in estimator.json, needed before that file has loaded. */
export const MAX_CHARS = 300;

type Reg = { coef: number[]; intercept: number };
type Error3 = { n: number; tokens_mdape: number; usd_mdape: number; usd_coverage: number };
export type Estimator = {
  model: string; price_per_1m: [number, number]; max_chars: number; longest_logged: number;
  base_tokens: Record<string, number>; offset: Record<string, number>; range: Record<string, [number, number]>;
  design: { mean: Record<string, number>; std: Record<string, number> };
  regs: { input_total: Reg; out_think: Reg };
  quantiles: { input_total: Record<string, [number, number]>; out_think: Record<string, [number, number]> };
  features: string[]; keywords: Record<string, string>; tables: Record<string, string[]>;
  state_names: string[]; state_codes: string[]; months: string[]; stop: string[]; vocab: string[];
  setups: { level: string; reasoning: boolean; name: string; n: number; right: number; lo: number; hi: number }[];
  real: boolean[][];
  tests: { bank: Error3; bank_averages: Error3; unseen: Error3; unseen_averages: Error3 };
};

/** One line, single spaces. */
export const clean = (text: string) => text.trim().split(/\s+/).join(" ");
/** Characters as people count them, not UTF-16 units. */
export const countChars = (text: string) => [...text].length;
/** Rough question tokens: one per word, digit or mark. */
export const approxTokens = (text: string) => (text.match(/[A-Za-z]+|[0-9]|[^A-Za-z0-9\s]/gu) ?? []).length;

const has = (re: RegExp, s: string) => Number(re.test(s));
const word = (w: string) => new RegExp(`\\b${w}\\b`);
const stem = (w: string) => (w.length > 3 && w.endsWith("s") ? w.slice(0, -1) : w);

/** preflight/features.question_features */
export function features(text: string, e: Estimator): Record<string, number> {
  const low = text.toLowerCase();
  const vocab = new Set(e.vocab), stems = new Set(e.vocab.map(stem)), stop = new Set(e.stop);
  const known = (w: string) => vocab.has(w) || stems.has(stem(w)) || e.state_names.includes(w) || e.months.includes(w);
  const codes = (text.match(/\b[A-Z]{2}\b/g) ?? []).some((w) => e.state_codes.includes(w));
  const f: Record<string, number> = {
    n_chars: countChars(text),
    n_words: (low.match(/[a-z0-9$,]+/g) ?? []).length,
    n_years: (low.match(/\b(19|20)\d{2}\b/g) ?? []).length,
    has_quarter: has(/\bq[1-4]\b|\bquarter/, low),
    has_month: Number(e.months.some((m) => word(m).test(low))),
    has_date_window: has(/\b\d+\s+(days?|months?)\b|\bwithin\b|\bbetween\b/, low),
    has_state: Number(codes || e.state_names.some((s) => word(s).test(low))),
    has_threshold: has(/\$\s?\d|\bmore than \d|\blonger than|\babove\b|\bover \d/, low),
    n_unknown_words: (low.match(/[a-z]+/g) ?? []).filter((w) => !stop.has(w) && w.length > 2 && !known(w)).length,
    n_tables: Object.values(e.tables).filter((ws) => ws.some((w) => word(w).test(low))).length,
  };
  for (const [k, pattern] of Object.entries(e.keywords)) f[k] = has(new RegExp(pattern), low);
  return f;
}

/** True when no word in the question points to one of the five tables. A plain word check, often wrong at the edges. */
export const offTopic = (text: string, e: Estimator) => features(text, e).n_tables === 0;

export type TypedSetup = QuoteSetup & { tokens_range: [number, number] };
export type TypedQuote = { setups: TypedSetup[]; verdicts: (Verdict | null)[]; pick: number };

/** Tokens and est. $ per setup, with the 80% range. chance_right holds the measured bank accuracy, not a prediction. */
export function quoteTyped(text: string, e: Estimator, value: number): TypedQuote {
  const f = features(text, e);
  const z = e.features.map((c) => (Math.min(e.range[c][1], Math.max(e.range[c][0], f[c])) - e.design.mean[c]) / e.design.std[c]);
  const [pin, pout] = e.price_per_1m;
  const top = new Set(e.setups.map((s) => s.level)).size - 1;
  const setups = e.setups.map((s, i): TypedSetup => {
    const prompt = e.base_tokens[s.level] + e.offset[s.level] + approxTokens(text);
    const level = Math.floor(i / 2) / top, r = Number(s.reasoning);
    const x = [...e.setups.map((_, j) => Number(i === j)), ...z, ...z.map((v) => v * level), ...z.map((v) => v * r),
      (Math.log(prompt) - e.design.mean.log_prompt) / e.design.std.log_prompt];
    const target = (t: "input_total" | "out_think") => {
      const { coef, intercept } = e.regs[t], [qlo, qhi] = e.quantiles[t][String(i)];
      const mu = coef.reduce((sum, c, j) => sum + c * x[j], intercept);
      const mid = Math.expm1(mu);
      return [mid, Math.min(Math.expm1(mu + qlo), mid), Math.max(Math.expm1(mu + qhi), mid)].map((v) => Math.max(v, 0));
    };
    const input = target("input_total"), out = target("out_think");
    const tokens = [0, 1, 2].map((k) => pyRound(input[k] + out[k]));
    const usd = [0, 1, 2].map((k) => (input[k] * pin + out[k] * pout) / 1e6) as [number, number, number];
    return { level: s.level, reasoning: s.reasoning, name: s.name, total_tokens: tokens[0], tokens_range: [tokens[1], tokens[2]],
      est_usd: usd, chance_right: [s.right / s.n, s.lo, s.hi] };
  });
  const rows = setups.map((s) => ({ name: s.name, usd: s.est_usd[0], acc: s.chance_right[0], tokens: s.total_tokens }));
  const side = (r: (typeof rows)[number]) => ({ name: r.name, accuracy: r.acc, tokens: r.tokens, cost: r.usd, predicted: false, acc_low: null, acc_high: null });
  const verdicts = rows.map((r, i) => {
    if (!i) return null;
    const v = verdictOf(side(rows[0]), side(r), value);
    return { ...v, sentence: v.sentence.replace("Out of 100 questions like this,", "Out of 100 questions at this price, going by accuracy on the question bank,") };
  });
  return { setups, verdicts, pick: rows.indexOf(bestValue(rows, e.real, value)) };
}

/* ------------------------------------------------------------------ share links */

// control, zero-width and text-direction characters, and broken surrogate pairs: never useful in a question
const HIDDEN = /[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]|\p{Surrogate}/gu;
export const plain = (text: string) => clean(text.replace(HIDDEN, " "));

export const TYPED_HASH = "#own";
export const isTypedHash = (hash: string) => hash === TYPED_HASH || hash.startsWith(`${TYPED_HASH}=`);

/** The text goes after the #, which browsers do not send to the server. */
export const linkHash = (text: string) =>
  `${TYPED_HASH}=${encodeURIComponent(plain(text)).replace(/[!'()*]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`)}`;

/** Text from a link: plain text within the limit, or a reason it was not loaded. */
export function readHash(hash: string): { text: string; problem: string | null } {
  if (!hash.startsWith(`${TYPED_HASH}=`)) return { text: "", problem: null };
  const raw = hash.slice(TYPED_HASH.length + 1);
  const tooLong = { text: "", problem: `The question in this link is over ${MAX_CHARS} characters, so it was not loaded.` };
  if (raw.length > MAX_CHARS * 12) return tooLong; // one character is at most 12 once encoded
  try {
    const text = plain(decodeURIComponent(raw));
    return countChars(text) > MAX_CHARS ? tooLong : { text, problem: null };
  } catch {
    return { text: "", problem: "The question in this link could not be read." };
  }
}

/* ------------------------------------------------------------------ loading */

export type EstLoad = { state: "loading" } | { state: "missing" } | { state: "ready"; data: Estimator };
let cache: Promise<Estimator | null> | null = null;

/** frontend/public/data/estimator.json, loaded only when someone opens "Type your own" on Ask. */
export function useEstimator(): EstLoad {
  const [load, setLoad] = useState<EstLoad>({ state: "loading" });
  useEffect(() => {
    let live = true;
    cache ??= fetch(`${import.meta.env.BASE_URL}data/estimator.json`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    cache.then((d) => live && setLoad(d ? { state: "ready", data: d } : { state: "missing" }));
    return () => { live = false; };
  }, []);
  return load;
}
