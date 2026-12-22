import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { Home } from "../src/pages/Home";

const cfg = (level: string, reasoning: boolean, tokens: number, est: number, chance: number, verdict: object | null) =>
  ({ level, reasoning, tokens, est_usd: est, correct: chance > 0.5, chance_right: chance, chance_n: 26, verdict });
const green = { color: "green", label: "Worth it", sentence: "Out of 100 questions like this, L0 gets 7 right. Worth it.",
  extra_tokens: 2000, extra_cost: 0.0005, extra_right_per_100: 93, cost_per_extra_right: 0.0005, tokens_per_extra_right: 2200 };
const summary = {
  generated_at: "2026-12-19T09:00:00+00:00", model: "gemini-3.5-flash-lite", runs_logged: 457, runs_total: 800, questions_logged: 61,
  value_of_right_answer: 1, estimate_note: "Dollar figures are estimates.",
  by_config: ["L0", "L1", "L2", "L3"].flatMap((level) => [false, true].map((reasoning) =>
    ({ level, reasoning, n: 56, right: 40, accuracy: 0.7, avg_tokens: 3000, avg_est_usd: 0.0013, avg_scan_mb: 60 }))),
  sample: { id: "Q008", question: "What was the total payout on auto claims for Texas members in Q3 2026?", difficulty: "medium",
    baseline: { level: "L0", reasoning: false }, chance_right_basis: "x",
    configs: [cfg("L0", false, 1446, 0.00088, 0.07, null), cfg("L2", false, 3504, 0.00136, 1, green)] },
};

test("hero quotes the sample question and the verdict follows the tariff", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => summary })));
  render(<MemoryRouter><Home /></MemoryRouter>);
  expect(await screen.findByText(/total payout on auto claims/)).toBeInTheDocument();
  const ticket = screen.getByRole("complementary", { name: "Verdict" });
  expect(within(ticket).getByText("Worth it")).toBeInTheDocument();
  expect(screen.getByLabelText("3,504")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("radio", { name: "L0" }));
  expect(await within(ticket).findByText("Baseline fare")).toBeInTheDocument();
  expect(screen.getByLabelText("1,446")).toBeInTheDocument();
  expect(screen.getByText(/n = 457/)).toBeInTheDocument();
});

test("trend lines carry the logged values per level and the bars carry their tooltip text", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => summary })));
  render(<MemoryRouter><Home /></MemoryRouter>);
  expect(await screen.findByRole("img", { name: /^Tokens by context level: L0 1,446, L1 0, L2 3,504, L3 0$/ })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: /^Chance right by context level: L0 7%/ })).toBeInTheDocument();
  const tip = document.querySelector('.bar-track[data-tip="L2 · reasoning on · 70% right · n = 56 · est. $0.13 / 100 q"]');
  expect(tip).not.toBeNull();
  expect(document.querySelector(".particles, canvas")).toBeNull(); // cursor particles are gone
});

test("missing export shows how to create it", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, json: async () => null })));
  vi.resetModules();
  const { Home: FreshHome } = await import("../src/pages/Home");
  render(<MemoryRouter><FreshHome /></MemoryRouter>);
  expect((await screen.findAllByText(/export_dashboard\.py/)).length).toBeGreaterThan(0);
});

test("a finished grid drops the in-progress label and shows the unseen-question line", async () => {
  const unseen = { questions_logged: 20, questions_total: 20, runs_logged: 160, runs_total: 160,
    by_config: ["L0", "L1", "L2", "L3"].flatMap((level) => [false, true].map((reasoning) =>
      ({ level, reasoning, n: 20, right: level === "L2" && !reasoning ? 19 : 18, accuracy: 0.9, avg_tokens: 3000,
         avg_est_usd: level === "L2" && !reasoning ? 0.0014 : 0.0049, avg_scan_mb: 60 }))) };
  const done = { ...summary, runs_logged: 800, runs_total: 800, unseen };
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => done })));
  vi.resetModules();
  const { Home: FreshHome } = await import("../src/pages/Home");
  render(<MemoryRouter><FreshHome /></MemoryRouter>);
  expect(await screen.findByText(/Grid complete/)).toBeInTheDocument();
  expect(screen.queryByText(/Grid in progress/)).toBeNull();
  expect(screen.getByRole("heading", { name: "Measured" })).toBeInTheDocument();
  const line = screen.getByText(/never used in training/);
  expect(line).toHaveTextContent("19/20 right for L2 without reasoning, est. $0.14 per 100 questions");
  expect(line).toHaveTextContent("18/20 right for L3 with reasoning, est. $0.49 per 100 questions");
});

test("an unfinished unseen grid shows its progress, not results", async () => {
  const unseen = { questions_logged: 12, questions_total: 20, runs_logged: 98, runs_total: 160, by_config: [] };
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ ...summary, unseen }) })));
  vi.resetModules();
  const { Home: FreshHome } = await import("../src/pages/Home");
  render(<MemoryRouter><FreshHome /></MemoryRouter>);
  expect(await screen.findByText(/Testing on 20 new questions/)).toHaveTextContent("98 of 160 runs logged");
  expect(screen.getByText(/Grid in progress/)).toBeInTheDocument();
});
