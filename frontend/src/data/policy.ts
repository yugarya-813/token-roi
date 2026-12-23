/**
 * Router and worth-it verdict in the browser: a line-by-line port of roi/verdict.py (verdict, fmt_usd) and
 * router/policy.py (pick_index, scan_check, choose and its reason). The site is static, so Settings changes
 * are applied here. tests/policy.test.ts checks every sentence against Python's output
 * (tests/fixtures/policy_cases.json, written by scripts/export_site.py).
 * Dollar figures are ESTIMATES (tokens x public paid price).
 */

export type Range3 = [number, number, number];
export type QuoteSetup = {
  level: string; reasoning: boolean; name: string; total_tokens: number; tokens_range?: [number, number];
  est_usd: Range3; chance_right: Range3;
};
export type Color = "green" | "yellow" | "red";
export type Verdict = {
  color: Color; label: string; sentence: string; extra_tokens: number; extra_cost: number;
  extra_right_per_100: number; cost_per_extra_right: number | null; tokens_per_extra_right: number | null;
};
type Setup = { name: string; accuracy: number; tokens: number; cost: number; predicted: boolean;
  acc_low: number | null; acc_high: number | null };

/** Python's round(): half to even. */
export function pyRound(x: number, nd = 0): number {
  const m = 10 ** nd, y = x * m, f = Math.floor(y), d = y - f;
  let r: number;
  if (Math.abs(d - 0.5) < 1e-9) r = f % 2 === 0 ? f : f + 1;
  else r = Math.round(y);
  return r / m;
}

function group(intPart: string): string {
  return intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** roi/verdict.fmt_usd: $1.20, $0.03, $0.0012, $0.00093 (two significant digits below a cent). */
export function fmtUsd(x: number): string {
  if (x === 0) return "$0";
  const sign = x < 0 ? "-" : "";
  const a = Math.abs(x);
  if (a >= 0.01) {
    const [i, f] = a.toFixed(2).split(".");
    return `${sign}$${group(i)}.${f}`;
  }
  const p = Number(a.toPrecision(2));
  const e = Math.floor(Math.log10(p));
  let s = p.toFixed(Math.max(0, 1 - e));
  if (s.includes(".")) s = s.replace(/0+$/, "").replace(/\.$/, "");
  return `${sign}$${s}`;
}

/** router/policy.fmt_bytes */
export function fmtBytes(n: number): string {
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)} GB`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(0)} MB`;
  return `${(n / 1e3).toFixed(0)} KB`;
}

function right(s: Setup): string {
  const n = pyRound(s.accuracy * 100);
  if (!s.predicted) return `${n}`;
  if (s.acc_low !== null && s.acc_high !== null)
    return `about ${n} (range ${pyRound(s.acc_low * 100)}-${pyRound(s.acc_high * 100)})`;
  return `about ${n}`;
}

/** roi/verdict.verdict: cheaper setup a vs richer setup b; value = what one right answer is worth ($). */
export function verdictOf(a: Setup, b: Setup, value = 1): Verdict {
  const extraTokens = b.tokens - a.tokens, extraCost = b.cost - a.cost, delta = b.accuracy - a.accuracy;
  const head = `Out of 100 questions like this, ${a.name} gets ${right(a)} right for ${fmtUsd(a.cost * 100)} `
    + `and ${b.name} gets ${right(b)} right for ${fmtUsd(b.cost * 100)}.`;
  if (delta <= 0)
    return { color: "red", label: "Not worth it", sentence: `${head} More tokens didn't help. Not worth it.`,
      extra_tokens: extraTokens, extra_cost: extraCost, extra_right_per_100: delta * 100,
      cost_per_extra_right: null, tokens_per_extra_right: null };
  const per = extraCost / delta, tokPer = extraTokens / delta, nMore = pyRound(delta * 100);
  const small = delta * 100 < 1;
  let buys: string;
  if (extraCost <= 0) {
    buys = `It costs no more and gets ${small ? "less than 1 more right answer per 100" : `${nMore} more right`}.`;
  } else {
    const more = small ? "less than 1 more right answer per 100" : `${nMore} more right answer${nMore !== 1 ? "s" : ""}`;
    buys = `The extra ${fmtUsd(extraCost * 100)} buys ${more} (${fmtUsd(per)} each).`;
  }
  const r = pyRound(per, 9);
  const [color, label]: [Color, string] = r < pyRound(0.8 * value, 9) ? ["green", "Worth it"]
    : r <= pyRound(1.2 * value, 9) ? ["yellow", "Close call"] : ["red", "Not worth it"];
  return { color, label, sentence: `${head} ${buys} ${label}.`, extra_tokens: extraTokens, extra_cost: extraCost,
    extra_right_per_100: delta * 100, cost_per_extra_right: per, tokens_per_extra_right: tokPer };
}

export function asSetup(s: QuoteSetup): Setup {
  return { name: s.name, accuracy: s.chance_right[0], tokens: s.total_tokens, cost: s.est_usd[0], predicted: true,
    acc_low: s.chance_right[1], acc_high: s.chance_right[2] };
}

/** Each setup against the first (cheapest, L0 reasoning off), as preflight/estimate.quote does. */
export function quoteVerdicts(setups: QuoteSetup[], value: number): (Verdict | null)[] {
  const base = setups[0];
  return setups.map((s, i) => (i === 0 ? null : verdictOf(asSetup(base), asSetup(s), value)));
}

export type ScanCheck = { blocked: boolean; reason: string };

/** router/policy.scan_check: a missing estimate or no limit never blocks here (run time decides). */
export function scanCheck(n: number | null, limit: number | null, source = "this query"): ScanCheck {
  if (limit === null) return { blocked: false, reason: "No scan limit set." };
  if (n === null)
    return { blocked: false, reason: `No scan estimate for ${source}; the ${fmtBytes(limit)} limit is checked on `
      + "the real SQL before it runs, and a query whose scan cannot be checked is not run." };
  if (n > limit)
    return { blocked: true, reason: `Blocked: ${source} would scan about ${fmtBytes(n)}, over your ${fmtBytes(limit)} limit.` };
  return { blocked: false, reason: `Scan OK: ${source} would scan about ${fmtBytes(n)}, under your ${fmtBytes(limit)} limit.` };
}

export const expectedValue = (p: number, usd: number, value: number) => p * value - usd;

/** router/policy.pick_index, value rule: highest expected value; ties (to 1e-12) go to the cheaper setup. */
export function pickIndex(ps: number[], usds: number[], value: number): number {
  let best = 0;
  for (let i = 1; i < ps.length; i++) {
    const a = pyRound(expectedValue(ps[i], usds[i], value), 12), b = pyRound(expectedValue(ps[best], usds[best], value), 12);
    if (a > b || (a === b && -usds[i] > -usds[best])) best = i;
  }
  return best;
}

export type Choice = { blocked: boolean; pick: QuoteSetup | null; pickIndex: number | null; scan: ScanCheck; reason: string };

/** router/policy.choose with the value rule. draftBytes: the draft SQL's dry-run scan (or null). */
export function choose(setups: QuoteSetup[], value: number, limit: number | null, draftBytes: number | null): Choice {
  const scan = scanCheck(draftBytes, limit, "the draft SQL for this question");
  if (scan.blocked)
    return { blocked: true, pick: null, pickIndex: null, scan,
      reason: `${scan.reason} No setup is run; ask a narrower question or raise the limit.` };
  const ps = setups.map((s) => s.chance_right[0]), usds = setups.map((s) => s.est_usd[0]);
  const i = pickIndex(ps, usds, value);
  return { blocked: false, pick: setups[i], pickIndex: i, scan, reason: reasonFor(setups, i, ps, usds, value) };
}

function reasonFor(setups: QuoteSetup[], i: number, ps: number[], usds: number[], value: number): string {
  const pick = setups[i];
  const head = `Picked ${pick.name}: about ${pyRound(ps[i] * 100)}% likely right for est. ${fmtUsd(usds[i] * 100)} per 100 questions.`;
  const others = setups.map((_, j) => j).filter((j) => j !== i);
  if (!others.length) return head;
  const richer = others.filter((j) => ps[j] > ps[i]);
  if (richer.length) {
    // max by (p, -usd): the first maximum in index order, as Python's max()
    let j = richer[0];
    for (const k of richer.slice(1)) if (ps[k] > ps[j] || (ps[k] === ps[j] && -usds[k] > -usds[j])) j = k;
    return `${head} Versus ${setups[j].name}: ${verdictOf(asSetup(pick), asSetup(setups[j]), value).sentence}`;
  }
  const cheaper = others.filter((k) => usds[k] < usds[i]);
  if (cheaper.length) {
    let j = cheaper[0];
    for (const k of cheaper.slice(1)) if (expectedValue(ps[k], usds[k], value) > expectedValue(ps[j], usds[j], value)) j = k;
    return `${head} Versus ${setups[j].name}: ${verdictOf(asSetup(setups[j]), asSetup(pick), value).sentence}`;
  }
  return `${head} No other setup is predicted to be more accurate.`;
}

export type RunCheck = { ran: boolean; kind: "ok" | "too-large" | "unchecked-blocked" | "unchecked-allowed" | "no-limit";
  reason: string };

/**
 * What happens at run time to the picked setup's logged SQL (agent/run.run_question with max_scan_bytes):
 * over the limit -> not run (ScanTooLarge); no estimate -> not run when unchecked = "block" (ScanUnchecked).
 */
export function runCheck(scanBytes: number | null, unchecked: boolean, limit: number | null,
                         onUnchecked: "block" | "allow"): RunCheck {
  if (limit === null) return { ran: true, kind: "no-limit", reason: "No scan limit set." };
  if (scanBytes === null && unchecked) {
    if (onUnchecked === "block")
      return { ran: false, kind: "unchecked-blocked", reason: "Not run: the scan of this query could not be checked "
        + "(the BigQuery dry run failed), and your settings block queries that cannot be checked." };
    return { ran: true, kind: "unchecked-allowed", reason: "Ran without a scan check: the BigQuery dry run failed, "
      + "and your settings allow queries that cannot be checked." };
  }
  const c = scanCheck(scanBytes, limit, "the real SQL");
  return c.blocked ? { ran: false, kind: "too-large", reason: `Not run. ${c.reason}` } : { ran: true, kind: "ok", reason: c.reason };
}
