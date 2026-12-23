import { describe, expect, it } from "vitest";
import casesJson from "./fixtures/policy_cases.json";
import questionsJson from "../public/data/questions.json";
import { choose, fmtBytes, fmtUsd, pyRound, quoteVerdicts, runCheck, scanCheck } from "../src/data/policy";
import type { QuestionsFile } from "../src/data/questions";

type Case = { id: string; value: number; limit: number; blocked: boolean; pick: string | null; reason: string;
  scan_reason: string; run_scan_reason: string | null;
  verdicts: { name: string; color: string; label: string; sentence: string }[] };
const cases = casesJson as unknown as Case[];
const qs = (questionsJson as unknown as QuestionsFile).questions;

describe("router and verdict match Python exactly (fixtures from scripts/export_site.py)", () => {
  it("has enough cases", () => expect(cases.length).toBeGreaterThanOrEqual(40));
  for (const c of cases) {
    it(`${c.id} at $${c.value}, limit ${c.limit / 1e6} MB`, () => {
      const q = qs.find((x) => x.id === c.id)!;
      const ch = choose(q.setups, c.value, c.limit, q.draft_scan_bytes);
      expect(ch.blocked).toBe(c.blocked);
      expect(ch.pick?.name ?? null).toBe(c.pick);
      expect(ch.reason).toBe(c.reason);
      expect(ch.scan.reason).toBe(c.scan_reason);
      if (ch.pickIndex !== null)
        expect(scanCheck(q.setups[ch.pickIndex].run.scan_bytes, c.limit, "the real SQL").reason).toBe(c.run_scan_reason);
      const vs = quoteVerdicts(q.setups, c.value).slice(1);
      expect(vs.map((v) => ({ color: v!.color, label: v!.label, sentence: v!.sentence })))
        .toEqual(c.verdicts.map(({ color, label, sentence }) => ({ color, label, sentence })));
    });
  }
});

describe("formatting helpers", () => {
  it("fmtUsd matches roi/verdict.fmt_usd", () => {
    expect([0, 1.2, 0.03, 0.0012, 0.00093, 0.001, 0.00001, 1234.5, -0.0041].map(fmtUsd))
      .toEqual(["$0", "$1.20", "$0.03", "$0.0012", "$0.00093", "$0.001", "$0.00001", "$1,234.50", "-$0.0041"]);
  });
  it("fmtBytes and Python rounding", () => {
    expect([1.2e9, 250e6, 5e3].map(fmtBytes)).toEqual(["1.2 GB", "250 MB", "5 KB"]);
    expect([pyRound(0.5), pyRound(1.5), pyRound(2.5), pyRound(2.6)]).toEqual([0, 2, 2, 3]);
  });
});

describe("run-time scan check", () => {
  it("blocks an unchecked scan by default and allows it when told to", () => {
    expect(runCheck(null, true, 1e9, "block")).toMatchObject({ ran: false, kind: "unchecked-blocked" });
    expect(runCheck(null, true, 1e9, "allow")).toMatchObject({ ran: true, kind: "unchecked-allowed" });
    expect(runCheck(3e9, false, 1e9, "block")).toMatchObject({ ran: false, kind: "too-large" });
    expect(runCheck(2e7, false, 1e9, "block")).toMatchObject({ ran: true, kind: "ok" });
  });
});
