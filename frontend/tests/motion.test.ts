import { spring } from "motion";
import { SPRING, DUR } from "../src/motion/tokens";

// Sample the shared spring from 0 to 1 the way Motion runs it (time in ms).
function sample() {
  const gen = spring({ keyframes: [0, 1], visualDuration: SPRING.visualDuration, bounce: SPRING.bounce });
  const out: { t: number; v: number }[] = [];
  for (let t = 0; t <= 1500; t += 2) out.push({ t, v: gen.next(t).value as number });
  return out;
}

test("shared spring overshoots 2-3% and never wobbles", () => {
  const s = sample();
  const peak = Math.max(...s.map((p) => p.v));
  expect(peak - 1).toBeGreaterThanOrEqual(0.02);
  expect(peak - 1).toBeLessThanOrEqual(0.03);
  // after the peak it never dips back below the target by more than 0.5% (one gentle overshoot, no ringing)
  const iPeak = s.findIndex((p) => p.v === peak);
  expect(Math.min(...s.slice(iPeak).map((p) => p.v))).toBeGreaterThan(0.995);
});

test("shared spring settles inside 500 ms", () => {
  const s = sample();
  const settled = s.find((_, i) => s.slice(i).every((q) => Math.abs(q.v - 1) < 0.01));
  expect(settled!.t).toBeLessThanOrEqual(500);
});

test("tween durations stay within 200-500 ms", () => {
  for (const d of Object.values(DUR)) { expect(d).toBeGreaterThanOrEqual(0.2); expect(d).toBeLessThanOrEqual(0.5); }
});
