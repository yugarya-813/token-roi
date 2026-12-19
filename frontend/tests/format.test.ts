import { fmtUsd, fmtPct, fmtInt } from "../src/data/summary";
import { scramble } from "../src/effects/DecodeText";

// same cases as tests/test_verdict.py::test_fmt_usd, so the site and the verdict agree
test.each([[0, "$0"], [1.2, "$1.20"], [0.03, "$0.03"], [0.0012, "$0.0012"], [0.00093, "$0.00093"], [0.003, "$0.003"], [-0.06, "-$0.06"]])(
  "fmtUsd(%s) = %s", (x, s) => expect(fmtUsd(x)).toBe(s));

test("percent and integer formatting", () => {
  expect(fmtPct(0.964)).toBe("96%");
  expect(fmtInt(3504)).toBe("3,504");
});

test("scramble resolves left to right and keeps spaces", () => {
  const text = "Read the fare";
  expect(scramble(text, 1)).toBe(text);
  const half = scramble(text, 0.5);
  expect(half.slice(0, 6)).toBe(text.slice(0, 6));
  expect(half[4]).toBe(" ");
  expect(half).toHaveLength(text.length);
});
