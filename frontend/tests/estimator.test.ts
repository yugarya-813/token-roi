import estimatorJson from "../public/data/estimator.json";
import summaryJson from "../public/data/summary.json";
import { approxTokens, clean, countChars, features, linkHash, MAX_CHARS, offTopic, plain, quoteTyped, readHash, type Estimator } from "../src/data/estimator";
import { bestValue, frontier } from "../src/data/frontier";
import fixture from "./fixtures/typed_cases.json";

const est = estimatorJson as unknown as Estimator;

test("every typed quote matches Python: 120 logged questions, the off-topic list and odd input", () => {
  expect(fixture.logged).toBe(120);
  expect(fixture.cases.length).toBeGreaterThan(150);
  for (const c of fixture.cases) {
    const q = clean(c.q);
    expect([c.q, approxTokens(q), offTopic(q, est)]).toEqual([c.q, c.approx_tokens, c.off_topic]);
    const f = features(q, est);
    expect([c.q, ...est.features.map((k) => f[k])]).toEqual([c.q, ...c.features]);
    fixture.values.forEach((value, vi) => {
      const { setups, pick } = quoteTyped(q, est, value);
      expect([c.q, value, setups[pick].name]).toEqual([c.q, value, c.picks[vi]]);
      if (vi) return;
      setups.forEach((s, i) => {
        expect([s.total_tokens, ...s.tokens_range]).toEqual(c.tokens[i]);
        s.est_usd.forEach((u, k) => expect(Math.abs(u / c.est_usd[i][k] - 1)).toBeLessThan(1e-9));
      });
    });
  }
});

test("accuracy shown is the measured bank accuracy, never a prediction", () => {
  const { setups } = quoteTyped("How many claims were filed in 2025?", est, 1);
  setups.forEach((s, i) => {
    const c = summaryJson.by_config[i];
    expect([s.level, s.reasoning, s.chance_right[0]]).toEqual([c.level, c.reasoning, c.right / c.n]);
  });
  expect(quoteTyped("Which adjuster closed the most open hail claims?", est, 1).setups.map((s) => s.chance_right)).toEqual(setups.map((s) => s.chance_right));
});

test("frontier and beaten setups match scripts/analyze.py", () => {
  const { rows, front, beaten } = fixture.frontier;
  const got = frontier(rows);
  expect(got.front.map((r) => r.name)).toEqual(front);
  expect(got.beaten).toEqual(beaten);
});

test("best value: noise never wins, and ties go to neither side", () => {
  const rows = [{ name: "a", usd: 1, acc: 0.5, tokens: 10 }, { name: "b", usd: 2, acc: 0.6, tokens: 20 }];
  expect(bestValue(rows, [[false, true], [true, false]], 100).name).toBe("b");
  expect(bestValue(rows, [[false, false], [false, false]], 100).name).toBe("a"); // a gain within noise
  expect(bestValue(rows, [[false, true], [true, false]], 1).name).toBe("a");     // too dear at $1
  const same = [{ name: "x", usd: 1, acc: 0.5 }, { name: "y", usd: 1, acc: 0.5 }];
  expect(frontier(same).front).toHaveLength(2);
});

test("share links: text sits after the #, survives a round trip, and stays plain text", () => {
  expect(MAX_CHARS).toBe(est.max_chars);
  for (const q of ["How many claims > $5,000 in TX (2025)?", "100% of members & 'policies' #1 = ?", "¿Cuántos claims? 日本 🚗", "<img src=x onerror=alert(1)>"]) {
    const h = linkHash(q);
    expect(h).toMatch(/^#own=[\w%.~-]+$/);
    expect(readHash(h)).toEqual({ text: q, problem: null });
  }
  expect(plain("a\u202Eb\u0000c\nd \uD800")).toBe("a b c d");
  expect(readHash("#own")).toEqual({ text: "", problem: null });
  expect(readHash("#own=%E0%A4%A").problem).toMatch(/could not be read/);
});

test("share links: text over the limit is refused, not cut", () => {
  const long = "🚗".repeat(MAX_CHARS);
  expect(countChars(readHash(linkHash(long)).text)).toBe(MAX_CHARS);
  expect(readHash(linkHash(`${long}x`))).toEqual({ text: "", problem: `The question in this link is over ${MAX_CHARS} characters, so it was not loaded.` });
  expect(readHash(`#own=${"a".repeat(1_000_000)}`).text).toBe("");
});
