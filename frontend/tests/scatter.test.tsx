import { fireEvent, render, screen, within } from "@testing-library/react";
import summaryJson from "../public/data/summary.json";
import { frontier } from "../src/data/frontier";
import { crosses, hits, placeLabels, type Dot } from "../src/data/labels";
import type { BudgetSetup } from "../src/data/summary";
import { CostScatter } from "../src/effects/CostScatter";
import { setReducedMotion } from "./setup";

const setups = summaryJson.budget.setups as BudgetSetup[];
let width = 900;
beforeEach(() => {
  setReducedMotion(true);
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(() => width);
});
afterEach(() => { vi.restoreAllMocks(); setReducedMotion(false); });

test("scatter: all 8 setups, with the frontier from docs/results.md on the line and the rest faded", () => {
  render(<CostScatter setups={setups} />);
  const front = [...document.querySelectorAll(".sc-point[data-front]")].map((e) => e.getAttribute("data-setup"));
  expect(document.querySelectorAll(".sc-point")).toHaveLength(8);
  expect(front).toEqual(["L0-off", "L1-off", "L2-off", "L2-on"]);
  expect(document.querySelector(".sc-line")!.getAttribute("d")!.match(/[ML]/g)).toHaveLength(4);
  expect(screen.getByRole("img", { name: /^L2 reasoning off: est\. \$0\.13 per 100 questions, 97% right \(95% range 92% to 99%, n = 100\)\. On the line/ })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: /^L3 reasoning on: .* Beaten by L2 reasoning off\.$/ })).toBeInTheDocument();
});

test("scatter: the table carries the same numbers as the logged summary", () => {
  render(<CostScatter setups={setups} />);
  const rows = within(document.querySelector(".sc-data table") as HTMLElement).getAllByRole("row", { hidden: true }).slice(1);
  expect(rows.map((r) => r.textContent)).toEqual(expect.arrayContaining(["L0 reasoning off$0.0419%13%–28%100None: on the line", "L1 reasoning on$0.7781%72%–87%100L2 reasoning off"]));
  expect(rows).toHaveLength(8);
});

test("scatter: focus shows a dot's numbers and leaving hides them", () => {
  render(<CostScatter setups={setups} />);
  const p = document.querySelector('.sc-point[data-setup="L1-on"]')!;
  expect(p).toHaveAttribute("tabindex", "0");
  fireEvent.focus(p);
  expect(document.querySelector(".sc-tip")).toHaveTextContent(/L1 reasoning onest\. \$0\.77 \/ 100 q81% right, n = 10095% range 72%–87%Beaten by L2 reasoning off/);
  fireEvent.blur(p);
  expect(document.querySelector(".sc-tip")).toBeNull();
});

test("labels never overlap each other, a dot or the line, from 280 to 1080 px wide", () => {
  for (let w = 280; w <= 1080; w += 20) {
    const x = (u: number) => 42 + (u * 100 / 0.8) * (w - 54), y = (a: number) => 26 + (1 - a) * 302;
    const line = frontier(setups.map((s) => ({ name: s.setup, usd: s.est_usd, acc: s.right / s.n }))).front.map((p): [number, number] => [x(p.usd), y(p.acc)]);
    const dots: Dot[] = setups.map((s) => ({ x: x(s.est_usd), y: y(s.right / s.n), r: 5, w: s.setup.length * 8.5, h: 15, range: [y(s.hi), y(s.lo)] }));
    const at = placeLabels(dots, { x: 45, y: 2, w: w - 45, h: 324 }, line);
    at.forEach((a, i) => {
      expect(a.x).toBeGreaterThanOrEqual(45); expect(a.x + a.w).toBeLessThanOrEqual(w);
      at.slice(i + 1).forEach((b) => expect([w, hits(a, b)]).toEqual([w, false]));
      line.slice(1).forEach((p, k) => expect([w, setups[i].setup, crosses(line[k], p, a)]).toEqual([w, setups[i].setup, false]));
      dots.forEach((d) => expect([w, hits(a, { x: d.x - d.r, y: d.y - d.r, w: 2 * d.r, h: 2 * d.r })]).toEqual([w, false]));
    });
  }
});
