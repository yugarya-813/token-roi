import { verdictOf } from "./policy";

/** One setup: est. $ (per question or per 100, as long as every row agrees) and accuracy as a share. */
export type Point = { name: string; usd: number; acc: number };

/**
 * Port of frontier() in scripts/analyze.py: the setups that no other setup beats on both cost and accuracy,
 * cheapest first, and for each beaten setup the one that beats it. Checked against Python in tests/estimator.test.ts.
 */
export function frontier<T extends Point>(rows: T[]): { front: T[]; beaten: Record<string, string> } {
  const beaten: Record<string, string> = {};
  for (const a of rows) {
    const better = rows.filter((b) => b !== a && b.usd <= a.usd && b.acc >= a.acc && (b.usd < a.usd || b.acc > a.acc));
    if (better.length) beaten[a.name] = better.reduce((m, b) => (b.usd < m.usd || (b.usd === m.usd && b.acc > m.acc) ? b : m)).name;
  }
  const front = rows.filter((r) => !(r.name in beaten)).sort((a, b) => a.usd - b.usd || a.acc - b.acc);
  return { front, beaten };
}

/**
 * Port of best_value() in scripts/analyze.py: start at the cheapest frontier setup and move to a richer one when
 * its verdict is green at this value of a right answer and the gain is bigger than noise (`real`, McNemar, from Python).
 */
export function bestValue<T extends Point & { tokens: number }>(rows: T[], real: boolean[][], value: number): T {
  const { front } = frontier(rows);
  const side = (r: T) => ({ name: r.name, accuracy: r.acc, tokens: r.tokens, cost: r.usd, predicted: false, acc_low: null, acc_high: null });
  let pick = front[0];
  for (const next of front.slice(1))
    if (verdictOf(side(pick), side(next), value).color === "green" && real[rows.indexOf(pick)][rows.indexOf(next)]) pick = next;
  return pick;
}
