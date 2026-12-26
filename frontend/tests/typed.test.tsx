import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, vi } from "vitest";
import estimatorJson from "../public/data/estimator.json";
import questionsJson from "../public/data/questions.json";
import { PRICE_MS, SETTLE_MS } from "../src/components/TypedQuote";
import { linkHash } from "../src/data/estimator";
import { DEFAULTS, writeSettings } from "../src/data/settings";
import { Ask } from "../src/pages/Ask";

const Q = "How many claims did Ohio members file in 2025?";
beforeEach(() => {
  localStorage.clear();
  act(() => writeSettings(DEFAULTS));
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({ ok: true, json: async () => (String(url).includes("estimator") ? estimatorJson : questionsJson) })));
  vi.useFakeTimers();
});
afterEach(() => { vi.useRealTimers(); });

function Where() { const l = useLocation(); return <output data-testid="url">{l.pathname + l.search + l.hash}</output>; }
const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
async function open(hash = "#own") {
  render(<MemoryRouter initialEntries={[`/ask${hash}`]}><Routes><Route path="/ask" element={<><Ask /><Where /></>} /></Routes></MemoryRouter>);
  await wait(0);
}
const box = () => screen.getByRole("textbox", { name: /Your question/ });
const type = (t: string) => fireEvent.change(box(), { target: { value: t } });
const status = () => document.querySelector('.typed-said')!.textContent;

test("typed: prices after a pause, picks by measured accuracy, and never writes the text to the address", async () => {
  await open();
  expect(screen.getByText(/Type a question to see its price/)).toBeInTheDocument();
  type(Q);
  await wait(PRICE_MS - 50);
  expect(document.querySelector(".quote-table")).toBeNull();
  await wait(60);
  const row = document.querySelector("tr[data-pick]") as HTMLElement;
  expect(within(row).getByText("L2 reasoning off")).toBeInTheDocument();
  expect(within(row).getByText("best pick")).toBeInTheDocument();
  expect(row.querySelector('[aria-label="97%"]')).not.toBeNull();   // 97 of 100 bank questions, not a prediction
  expect(screen.getByRole("columnheader", { name: "Measured accuracy, n = 100" })).toBeInTheDocument();
  expect(screen.getByText("Typed: price only")).toBeInTheDocument();
  expect(screen.getByText("This is a price only. It doesn't mean the data can answer the question.")).toBeInTheDocument();
  expect(screen.queryByText(/router pick|Result \(replayed/)).toBeNull();
  expect(screen.getByTestId("url")).toHaveTextContent(/^\/ask#own$/);
});

test("typed: one message for screen readers per pause, not per key", async () => {
  await open();
  const heard: string[] = [];
  for (let i = 1; i <= Q.length; i++) { type(Q.slice(0, i)); await wait(60); if (status()) heard.push(status()!); }
  expect(heard).toEqual([]);
  await wait(SETTLE_MS);
  expect(status()).toMatch(/^Priced\. Best pick L2 reasoning off: about [\d,]+ tokens, est\. \$0\.\d+ per 100 questions\.$/);
});

test("typed: off-topic shows no price until asked, waits for a longer pause, and resets when emptied", async () => {
  await open();
  type("What's the weather in Paris?");
  await wait(PRICE_MS + 10);
  expect(screen.queryByText("I don't recognize this as a question about the insurance data.")).toBeNull(); // might still be typing
  await wait(SETTLE_MS);
  expect(screen.getByRole("heading", { name: "I don't recognize this as a question about the insurance data." })).toBeInTheDocument();
  expect(document.querySelector(".quote-table")).toBeNull();
  expect(document.querySelector(".typed-readout .readout")).toHaveTextContent("--");
  expect(status()).toMatch(/^I don't recognize this .* Use Price it anyway to see one\.$/);
  fireEvent.click(screen.getByRole("button", { name: "Price it anyway" }));
  await wait(0);
  expect(document.querySelectorAll(".quote-table tbody tr")).toHaveLength(8);
  expect(screen.getByRole("heading", { name: "What's the weather in Paris?" })).toHaveFocus();
  expect(screen.getByText(/^Priced anyway/)).toBeInTheDocument();
  expect(screen.getByText(/^This is a price only\./)).toBeInTheDocument();
  type(""); await wait(0);
  type("Who won the World Cup in 2022?"); await wait(SETTLE_MS + 10);
  expect(screen.getByRole("button", { name: "Price it anyway" })).toBeInTheDocument();
});

test("typed: empty, pasted and over-long text; Enter prices at once", async () => {
  await open();
  expect(screen.getByRole("button", { name: "Copy link" })).toBeDisabled();
  type("  \n  "); await wait(SETTLE_MS);
  expect(screen.getByText(/Type a question to see its price/)).toBeInTheDocument();
  type(`  ${"claims ".repeat(80)}`); await wait(0);
  expect(screen.getByText(/That is 559 characters\. Shorten it to 300/)).toBeInTheDocument();
  expect(box()).toHaveAttribute("aria-invalid", "true");
  expect(screen.getByRole("button", { name: "Copy link" })).toBeDisabled();
  type("How many claims\r\n\r\n  in   2025?");
  fireEvent.keyDown(box(), { key: "Enter" });
  await wait(0);
  expect(screen.getByRole("heading", { name: "How many claims in 2025?" })).toBeInTheDocument();
});

test("typed: a share link opens as plain text; editing takes the text out of the address", async () => {
  const evil = '<img src=x onerror="alert(1)"> claims in TX?';
  await open(linkHash(evil));
  expect(box()).toHaveValue(evil);
  expect(screen.getByRole("heading", { name: evil })).toBeInTheDocument();
  expect(document.querySelector("img")).toBeNull();
  type("How many claims in TX?");
  expect(screen.getByTestId("url")).toHaveTextContent(/^\/ask#own$/);
});

test("typed: a link with too much text loads nothing and says so", async () => {
  await open(linkHash("claims ".repeat(80)));
  expect(box()).toHaveValue("");
  expect(screen.getAllByText(/over 300 characters, so it was not loaded/)).toHaveLength(2); // on screen and announced
});

test("typed: Copy link copies the text after the #, or shows the link when the clipboard is blocked", async () => {
  const write = vi.fn(async () => {});
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: write } });
  await open();
  type(Q); await wait(SETTLE_MS);
  fireEvent.click(screen.getByRole("button", { name: "Copy link" })); await wait(0);
  expect(write).toHaveBeenCalledWith(`${location.origin}/ask${linkHash(Q)}`);
  expect(screen.getByText("Link copied. It contains your question.")).toBeInTheDocument();
  write.mockRejectedValueOnce(new Error("blocked"));
  fireEvent.click(screen.getByRole("button", { name: "Copy link" })); await wait(0);
  expect(screen.getByLabelText("Copy this link by hand:")).toHaveValue(`${location.origin}/ask${linkHash(Q)}`);
  vi.unstubAllGlobals();
});

test("ask: switching to a typed question and back keeps the logged question", async () => {
  await open("?q=Q086");
  expect(screen.getByText("Logged: price and real result")).toBeInTheDocument();
  expect(screen.getByText(/Result \(replayed from the logged run\)/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("radio", { name: "Type your own" })); await wait(0);
  expect(box()).toBeInTheDocument();
  fireEvent.click(screen.getByRole("radio", { name: "Logged questions" })); await wait(0);
  expect(screen.getByTestId("url")).toHaveTextContent(/^\/ask\?q=Q086$/);
  expect(document.querySelector(".qcard .label")).toHaveTextContent("Q086");
});
