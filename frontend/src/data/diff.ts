import type { QSetup } from "./questions";

/** The bank's traps in plain words (from the definitions in warehouse/schema_docs.yaml). */
export const RULES: Record<string, string> = {
  payout_paid_only: "Payout means paid claims only.",
  exclude_test_accounts: "Leave out internal test accounts.",
  exclude_duplicates: "Leave out duplicate claims.",
  reversed_payments: "Leave out reversed payments.",
  expense_vs_indemnity: "Count money paid to members, not claim handling costs.",
  member_vs_risk_state: "Tell the member's home state from the state of the insured car or property.",
  open_vs_reopened: "Reopened claims count as open.",
  active_policy: "Active policies are those with status active, not expired, cancelled or lapsed.",
  data_range: "The data ends on 2026-11-30, so later dates can't be answered.",
  dates_and_quarters: "Use the claim date and calendar quarters.",
};

/**
 * The run worth comparing with: the nearest setup with the opposite result, by context level first and
 * the same reasoning setting on a tie. If every setup agrees, the nearest one.
 */
export function compareTarget(setups: QSetup[], s: QSetup): QSetup {
  const far = (x: QSetup) => Math.abs(Number(x.level[1]) - Number(s.level[1])) + (x.reasoning === s.reasoning ? 0 : 0.5);
  const rest = setups.filter((x) => x !== s).sort((a, b) => far(a) - far(b));
  return rest.find((x) => x.run.correct !== s.run.correct) ?? rest[0];
}

export type DiffLine = { kind: "same" | "del" | "add"; text: string };

/** Line diff (longest common subsequence); indentation, spacing and WHERE vs AND don't count as changes. */
export function diffLines(from: string, to: string): DiffLine[] {
  const a = from.trimEnd().split("\n"), b = to.trimEnd().split("\n");
  const key = (x: string) => x.trim().replace(/\s+/g, " ").replace(/^(WHERE|AND) /i, "");
  const lcs = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      lcs[i][j] = key(a[i]) === key(b[j]) ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
  const out: DiffLine[] = [];
  let i = 0, j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && key(a[i]) === key(b[j])) { out.push({ kind: "same", text: b[j] }); i++; j++; }
    else if (i < a.length && (j >= b.length || lcs[i + 1][j] >= lcs[i][j + 1])) out.push({ kind: "del", text: a[i++] });
    else out.push({ kind: "add", text: b[j++] });
  }
  return out;
}
