import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, vi } from "vitest";
import questionsJson from "../public/data/questions.json";
import summaryJson from "../public/data/summary.json";
import { Analysis } from "../src/pages/Analysis";
import { Ask } from "../src/pages/Ask";
import { Results } from "../src/pages/Results";
import { Settings } from "../src/pages/Settings";
import { DEFAULTS, readSettings, writeSettings } from "../src/data/settings";

// the real exported files: every number on these pages comes from them
beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true, json: async () => (String(url).includes("questions.json") ? questionsJson : summaryJson),
  })));
  localStorage.clear();
});

const at = (path: string, el: React.ReactNode, route = path.split("?")[0]) =>
  render(<MemoryRouter initialEntries={[path]}><Routes><Route path={route} element={el} /></Routes></MemoryRouter>);

test("ask: the router picks for Q008, the ticket shows its verdict, and the result links to Results", async () => {
  at("/ask?q=Q008", <Ask />);
  expect(await screen.findByRole("heading", { level: 2, name: /total payout on auto claims for Texas/ })).toBeInTheDocument();
  expect(screen.getByText(/can't run new questions/)).toBeInTheDocument();
  const pick = document.querySelector("tr[data-pick]")!;
  expect(within(pick as HTMLElement).getByText("router pick")).toBeInTheDocument();
  expect(screen.getByText(/^Picked L3 reasoning off: about \d+% likely right/)).toBeInTheDocument();
  expect(screen.getByText(/Scan OK: the draft SQL for this question would scan about/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "See the SQL and actual vs predicted" })).toHaveAttribute("href", "/results?q=Q008&setup=L3-off");
  fireEvent.click(screen.getByRole("button", { name: "L0 reasoning off" }));
  expect(within(screen.getByRole("complementary", { name: "Verdict" })).getByText("Baseline fare")).toBeInTheDocument();
});

test("ask: Q086's pick cannot be scan-checked, so it is blocked by default and runs when allowed", async () => {
  at("/ask?q=Q086", <Ask />);
  expect(await screen.findByText(/Not run: the scan of this query could not be checked/)).toBeInTheDocument();
  act(() => writeSettings({ ...DEFAULTS, onUnchecked: "allow" }));
  expect(await screen.findByText(/Ran without a scan check/)).toBeInTheDocument();
});

test("ask: a higher value of a right answer changes the pick; a tight limit blocks before running", async () => {
  at("/ask?q=Q086", <Ask />);
  await screen.findByText(/^Picked L3 reasoning off/);
  act(() => writeSettings({ ...DEFAULTS, value: 10 }));
  expect(await screen.findByText(/^Picked L3 reasoning on/)).toBeInTheDocument();
  act(() => writeSettings({ ...DEFAULTS, maxScanMb: 50 }));
  expect(await screen.findByText(/No setup is run; ask a narrower question or raise the limit/)).toBeInTheDocument();
});

test("ask: search filters the logged questions", async () => {
  at("/ask", <Ask />);
  const box = await screen.findByRole("searchbox");
  fireEvent.change(box, { target: { value: "zzzz no such question" } });
  expect(screen.getByText("No logged question matches.")).toBeInTheDocument();
  fireEvent.change(box, { target: { value: "Q086" } });
  expect(screen.getByText("1 shown")).toBeInTheDocument();
});

test("results: Q008 at L3 off shows the SQL, the answer and actual vs predicted", async () => {
  at("/results?q=Q008&setup=L3-off", <Results />);
  expect(await screen.findByText("SQL the agent ran")).toBeInTheDocument();
  expect(document.querySelector(".sql code")!.textContent).toMatch(/SELECT/i);
  expect(screen.getByText("Actual vs predicted")).toBeInTheDocument();
  expect(screen.getByText(/^960 runs · [\d,]+ right$/)).toBeInTheDocument();
});

test("results: an unknown run says so", async () => {
  at("/results?q=Q999&setup=L3-off", <Results />);
  expect(await screen.findByText(/No logged run for Q999/)).toBeInTheDocument();
});

test("analysis: router, scan and safety tables come from the exported summary", async () => {
  at("/analysis", <Analysis />);
  expect(await screen.findByRole("heading", { name: "Router" })).toBeInTheDocument();
  expect(screen.getAllByText("Value router ($1.00) + scan limit 1.0 GB").length).toBeGreaterThan(0);
  expect(screen.getByRole("heading", { name: "Scan limit" })).toBeInTheDocument();
  expect(screen.getByText("correlated subquery")).toBeInTheDocument();
  const safety = screen.getByRole("heading", { name: "Safety" }).closest("section")!;
  expect(within(safety).getAllByText("Forbidden SQL run").length).toBe(2);   // the stat and the table column
  expect(within(safety).getAllByText("declined").length).toBeGreaterThan(0);
});

test("settings: steppers save to this browser and reset restores the defaults", async () => {
  at("/settings", <Settings />);
  fireEvent.click(screen.getByRole("button", { name: "Raise the value" }));
  expect(readSettings().value).toBe(2);
  fireEvent.click(screen.getByRole("button", { name: "Lower the scan limit" }));
  expect(readSettings().maxScanMb).toBe(500);
  fireEvent.click(screen.getByRole("radio", { name: "Run it anyway" }));
  expect(readSettings().onUnchecked).toBe("allow");
  const input = screen.getByLabelText("Value of a right answer in dollars");
  fireEvent.change(input, { target: { value: "$5000" } });
  fireEvent.blur(input);
  expect(readSettings().value).toBe(100);           // clamped to the range
  fireEvent.click(screen.getByRole("button", { name: "Reset to defaults" }));
  expect(readSettings()).toEqual(DEFAULTS);
});

test("results: with no run in the URL, opens Q008 at the router's pick with predicted vs actual bars", async () => {
  at("/results", <Results />);
  expect(await screen.findByText("SQL the agent ran")).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 2, name: /total payout on auto claims for Texas/ })).toBeInTheDocument();
  expect(screen.getByText(/^Q008 · L3 reasoning off/)).toBeInTheDocument();
  expect(screen.getByRole("img", { name: /^Tokens: predicted [\d,]+ \(range [\d,]+ to [\d,]+\), actual [\d,]+, (inside|outside) the range$/ })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: /^Est\. \$: predicted \$/ })).toBeInTheDocument();
});

test("ask: the New pill shows only the 20 questions written after training", async () => {
  at("/ask", <Ask />);
  await screen.findByRole("searchbox");
  fireEvent.click(screen.getByRole("radio", { name: "New" }));
  expect(screen.getByText("20 shown")).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: "New" })).toHaveAttribute("aria-checked", "true");
});

test("settings: a change announces 'Ask page updated'", async () => {
  at("/settings", <Settings />);
  fireEvent.click(screen.getByRole("button", { name: "Raise the scan limit" }));
  expect(await screen.findByText("Ask page updated")).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: "Block it (default)" })).toHaveAttribute("aria-checked", "true");
});
