import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, vi } from "vitest";
import questionsJson from "../public/data/questions.json";
import summaryJson from "../public/data/summary.json";
import { advise, cleanVolume, fromSlider, monthOf, toSlider } from "../src/data/budget";
import { compareTarget, diffLines, RULES } from "../src/data/diff";
import type { Question } from "../src/data/questions";
import type { BudgetData, Wall } from "../src/data/summary";
import { QuestionWall, wallCounts } from "../src/effects/QuestionWall";
import { Budget } from "../src/pages/Budget";
import { Results } from "../src/pages/Results";
import { setReducedMotion } from "./setup";

const budget = summaryJson.budget as BudgetData, wall = summaryJson.wall as Wall;
const questions = questionsJson.questions as unknown as Question[];
beforeEach(() => {
  setReducedMotion(false);
  localStorage.clear();
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true, json: async () => (String(url).includes("questions.json") ? questionsJson : summaryJson) })));
});
const at = (path: string, el: React.ReactNode) =>
  render(<MemoryRouter initialEntries={[path]}><Routes><Route path={path.split("?")[0]} element={el} /></Routes></MemoryRouter>);

test("wall counts: L1 to L2 fixed 61 and broke 0; every column matches the logged totals", () => {
  expect(wallCounts(wall, "L2-off", "L1-off")).toEqual({ right: 97, fixed: 61, broke: 0 });
  expect(wallCounts(wall, "L3-on", "L2-on")).toEqual({ right: 94, fixed: 0, broke: 4 });
  for (const c of summaryJson.by_config)
    expect(wallCounts(wall, `${c.level}-${c.reasoning ? "on" : "off"}`, null).right).toBe(c.right);
});

test("wall: reduced motion opens at L2; a tile links to its run and, when it changed, to the comparison", () => {
  setReducedMotion(true);
  render(<MemoryRouter><QuestionWall wall={wall} /></MemoryRouter>);
  expect(document.querySelectorAll(".tile")).toHaveLength(100);
  expect(document.querySelectorAll(".tile[data-right]")).toHaveLength(97);
  expect(screen.getByRole("link", { name: /^Q008, right:/ })).toHaveAttribute("href", "/results?q=Q008&setup=L2-off&vs=L1-off");
  expect(document.querySelectorAll('.tile[tabindex="0"]')).toHaveLength(1);
  fireEvent.click(screen.getByRole("switch"));
  expect(document.querySelectorAll(".tile[data-right]")).toHaveLength(98);
});

test("wall: climbs L0, L1, L2 once by itself, and a touch stops it", async () => {
  vi.useFakeTimers();
  try {
    const { unmount } = render(<MemoryRouter><QuestionWall wall={wall} /></MemoryRouter>);
    const lit = () => document.querySelectorAll(".tile[data-right]").length;
    expect(lit()).toBe(19);
    await act(async () => {}); // the in-view signal arrives first, then the clock starts
    await act(async () => { await vi.advanceTimersByTimeAsync(700); });
    expect(lit()).toBe(36);
    await act(async () => { await vi.advanceTimersByTimeAsync(1300); });
    expect(lit()).toBe(97);
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(lit()).toBe(97);
    unmount();
    render(<MemoryRouter><QuestionWall wall={wall} /></MemoryRouter>);
    fireEvent.pointerDown(document.querySelector(".wall")!);
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(lit()).toBe(19);
  } finally { vi.useRealTimers(); }
});

test("budget math matches docs/results.md at 100,000 questions", () => {
  const by = (s: string) => monthOf(budget.setups.find((x) => x.setup === s)!, 100_000);
  expect(by("L3-on")).toMatchObject({ right: 94_000, lo: 87_523, hi: 97_221, wrong: 6_000 });
  expect(by("L3-on").usd).toBeCloseTo(527.55, 2);
  expect(by("L2-off").usd).toBeCloseTo(129.38, 2);
});

test("budget advice: noise, real gains and the best setup each get their own sentence", () => {
  expect(advise(budget, "L3-on", 100_000)).toMatchObject({ label: "Switch and save", sentence: expect.stringMatching(/saves about est\. \$398\.17 a month.*within noise/) });
  expect(advise(budget, "L1-on", 100_000).sentence).toMatch(/saves about est\. \$640\.60 a month and gets about 16,000 more right answers/);
  expect(advise(budget, "L1-off", 100_000)).toMatchObject({ label: "Worth the extra", sentence: expect.stringMatching(/61,000 more right answers/) });
  expect(advise(budget, "L2-off", 100_000)).toMatchObject({ label: "Best value already", sentence: expect.stringMatching(/No pricier setup/) });
  for (const s of budget.setups) for (const n of [100, 100_000, 10_000_000]) expect(advise(budget, s.setup, n).sentence).toMatch(/est\. \$/);
});

test("budget volume: typed text is cleaned and clamped; the slider round-trips its ends", () => {
  expect([cleanVolume("250,000"), cleanVolume("5"), cleanVolume("abc"), cleanVolume("-4"), cleanVolume(""), cleanVolume("1e12")])
    .toEqual([250_000, 100, null, null, null, 10_000_000]);
  expect([fromSlider(0), fromSlider(60), fromSlider(100)]).toEqual([100, 100_000, 10_000_000]);
  expect(toSlider(100_000)).toBeCloseTo(60);
});

test("budget page: reads the link, updates the ticket and the table", async () => {
  at("/budget?n=100000&now=L3-on", <Budget />);
  const ticket = await screen.findByRole("complementary", { name: "Budget advice" });
  expect(within(ticket).getByText("Switch and save")).toBeInTheDocument();
  expect(screen.getByLabelText("$527.55")).toBeInTheDocument();
  expect(document.title).toBe("Budget · Token ROI Tracker");
  const n = screen.getByLabelText("Questions a month");
  fireEvent.focus(n); fireEvent.change(n, { target: { value: "200,000" } }); fireEvent.blur(n);
  expect(screen.getByLabelText("$1,055.10")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "L2 reasoning off" }));
  expect(await screen.findByText("Best value already")).toBeInTheDocument();
});

test("budget page: a bad link falls back to the defaults", async () => {
  at("/budget?n=lots&now=L9-off", <Budget />);
  expect(await screen.findByLabelText("Questions a month")).toHaveValue("100,000");
  expect(screen.getByLabelText("$527.55")).toBeInTheDocument();
});

test("line diff keeps shared lines, ignores indentation and rebuilds both queries", () => {
  const d = diffLines("SELECT a\nFROM t\nWHERE x", "SELECT a\n  FROM t\nWHERE y\n  AND z");
  expect(d.map((l) => l.kind)).toEqual(["same", "same", "del", "add", "add"]);
  expect(diffLines("FROM t\nWHERE a\n  AND b", "FROM t\nWHERE b").map((l) => l.kind)).toEqual(["same", "del", "same"]);
  for (const q of questions) {
    const [a, b] = [q.setups[2].run.sql, q.setups[4].run.sql];
    if (!a || !b) continue;
    const out = diffLines(a, b), squash = (s: string) => s.replace(/\s+/g, " ").replace(/\b(WHERE|AND) /gi, "").trim();
    expect(squash(out.filter((l) => l.kind !== "del").map((l) => l.text).join("\n"))).toBe(squash(b));
    expect(squash(out.filter((l) => l.kind !== "add").map((l) => l.text).join("\n"))).toBe(squash(a));
  }
});

test("compare: picks the nearest opposite result, and every rule has plain words", () => {
  const q8 = questions.find((q) => q.id === "Q008")!;
  expect(compareTarget(q8.setups, q8.setups[4]).name).toBe("L1 reasoning off");
  for (const q of questions) {
    for (const s of q.setups) expect(compareTarget(q.setups, s)).not.toBe(s);
    for (const t of q.traps) expect(RULES[t]).toBeTruthy();
  }
});

test("results: compare shows both answers, the rules and the changed lines, and follows the picker", async () => {
  at("/results?q=Q008&setup=L2-off&vs=L1-off", <Results />);
  const box = (await screen.findByRole("heading", { name: "What changed" })).closest("section")!;
  expect(within(box).getByText("Leave out duplicate claims.")).toBeInTheDocument();
  expect(box.querySelectorAll('.diff-line[data-kind="add"]').length).toBeGreaterThan(0);
  expect(document.title).toBe("Results Q008, L2 reasoning off · Token ROI Tracker");
  fireEvent.change(within(box).getByRole("combobox"), { target: { value: "L0-off" } });
  expect(within(box).getByText("Compared with: L0 reasoning off")).toBeInTheDocument();
});
