import { fmtUsd, pyRound } from "./policy";
import { slugName } from "./questions";
import type { BudgetData, BudgetSetup } from "./summary";

/**
 * Monthly budget from the logged averages: est. $ per question x questions, share right x questions.
 * The best-value setup and the paired tests come from Python (scripts/export_dashboard.py, same rule as
 * docs/results.md); nothing statistical is computed here.
 */
export const VOLUME = { min: 100, max: 10_000_000, start: 100_000 };
const DECADES = Math.log10(VOLUME.max / VOLUME.min);

export function cleanVolume(x: unknown): number | null {
  const n = Math.round(Number(String(x ?? "").replace(/[,\s]/g, "")));
  return Number.isFinite(n) && n > 0 ? Math.min(VOLUME.max, Math.max(VOLUME.min, n)) : null;
}
/** Slider position 0..100 on a log scale; dragging lands on two-digit round numbers. */
export const toSlider = (n: number) => (Math.log10(n / VOLUME.min) / DECADES) * 100;
export function fromSlider(p: number): number {
  const x = VOLUME.min * 10 ** ((p / 100) * DECADES), m = 10 ** (Math.floor(Math.log10(x) + 1e-9) - 1);
  return Math.min(VOLUME.max, Math.round(x / m) * m);
}

export type Month = { slug: string; name: string; usd: number; right: number; lo: number; hi: number; wrong: number };
export function monthOf(s: BudgetSetup, n: number): Month {
  const right = pyRound((s.right / s.n) * n);
  return { slug: s.setup, name: slugName(s.setup), usd: s.est_usd * n, right, lo: pyRound(s.lo * n), hi: pyRound(s.hi * n), wrong: n - right };
}

export type Advice = { color: "green" | "yellow"; label: string; sentence: string };
const int = (x: number) => Math.round(x).toLocaleString("en-US");

/** Your setup today against the best-value one, in one or two plain sentences. */
export function advise(d: BudgetData, nowSlug: string, n: number): Advice {
  const now = d.setups.find((s) => s.setup === nowSlug)!, best = d.setups.find((s) => s.setup === d.best)!;
  const a = monthOf(now, n), b = monthOf(best, n);
  if (now === best) {
    const richer = d.setups.filter((s) => s.est_usd > best.est_usd);
    return { color: "green", label: "Best value already",
      sentence: `${b.name} costs about est. ${fmtUsd(b.usd)} a month for about ${int(b.right)} right answers.`
        + (richer.every((s) => !s.real || s.best_fixes > s.best_breaks) ? " No pricier setup got more right by a margin bigger than noise." : "") };
  }
  const saves = a.usd - b.usd, more = b.right - a.right;
  if (!now.real) {
    const same = `They got ${now.right} and ${best.right} of ${best.n} test questions right, a gap within noise, so expect about the same quality.`;
    return saves > 0
      ? { color: "green", label: "Switch and save", sentence: `Moving from ${a.name} to ${b.name} saves about est. ${fmtUsd(saves)} a month. ${same}` }
      : { color: "yellow", label: "Too close to call", sentence: `${b.name} costs about est. ${fmtUsd(-saves)} more a month. ${same}` };
  }
  return saves > 0
    ? { color: "green", label: "Switch and save",
        sentence: `Moving from ${a.name} to ${b.name} saves about est. ${fmtUsd(saves)} a month and gets about ${int(more)} more right answers.` }
    : { color: "green", label: "Worth the extra",
        sentence: `Moving from ${a.name} to ${b.name} costs about est. ${fmtUsd(-saves)} more a month and gets about ${int(more)} more right answers (est. ${fmtUsd(-saves / more)} each).` };
}
