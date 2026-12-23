import "@fontsource-variable/big-shoulders-display";
import "@fontsource-variable/martian-mono";
import "@fontsource-variable/schibsted-grotesk";
import "./index.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { MotionConfig } from "motion/react";
import { App } from "./App";
import { preloadSummary } from "./data/summary";

// The page is blank until this script runs, so wait (at most 800 ms in all) for the three web fonts and
// the summary data first: text then never reflows from a fallback font, and the home meter never grows
// when its numbers arrive. Both used to cause layout shift.
const FONTS = ['800 1em "Big Shoulders Display Variable"', '400 1em "Martian Mono Variable"', '400 1em "Schibsted Grotesk Variable"'];
const fontsReady = typeof document !== "undefined" && document.fonts?.load
  ? Promise.race([Promise.all([...FONTS.map((f) => document.fonts.load(f)), preloadSummary()]), new Promise((r) => setTimeout(r, 800))]).catch(() => undefined)
  : Promise.resolve();

fontsReady.then(() => createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <MotionConfig reducedMotion="user">
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </MotionConfig>
  </StrictMode>,
));
