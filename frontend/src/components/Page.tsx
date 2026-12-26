import { useEffect, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { motion } from "motion/react";
import { CheckDraw } from "../effects/CheckDraw";
import { useReveal } from "../effects/Reveal";
import { BaseMark, CloseMark, CrossMark } from "../pages/Home";
import type { Color } from "../data/policy";
import { fmtBytes, fmtUsd } from "../data/policy";
import type { Settings } from "../data/settings";

/** Browser-tab title: "Ask Q008 · Token ROI Tracker". */
export function usePageTitle(title: string) {
  useEffect(() => { document.title = `${title} · Token ROI Tracker`; }, [title]);
}

export function PageHead({ title, lede, children }: { title: string; lede: ReactNode; children?: ReactNode }) {
  const reveal = useReveal();
  return (
    <header className="page-head">
      <motion.h1 {...reveal(0)}>{title}</motion.h1>
      <motion.p className="page-lede" {...reveal(1)}>{lede}</motion.p>
      {children && <motion.div {...reveal(2)}>{children}</motion.div>}
    </header>
  );
}

/** Verdict mark in the ticket's style: green check, yellow "!", red cross, grey baseline dash. */
export function Mark({ color, play }: { color: Color | "base"; play?: string }) {
  if (color === "green") return <CheckDraw play={play ?? "static"} />;
  if (color === "yellow") return <CloseMark />;
  if (color === "red") return <CrossMark />;
  return <BaseMark />;
}

/** One line that says which settings drive the router on this page, with a link to change them. */
export function SettingsLine({ s }: { s: Settings }) {
  return (
    <p className="settings-line">
      <span className="label">Your settings</span>
      A right answer is worth <b>{fmtUsd(s.value)}</b>; scan limit <b>{fmtBytes(s.maxScanMb * 1e6)}</b>; a query whose
      scan can't be checked is <b>{s.onUnchecked === "block" ? "blocked" : "allowed"}</b>. <Link to="/settings">Change</Link>
    </p>
  );
}

export function Loading({ what }: { what: string }) {
  return <p className="empty" role="status">Loading {what}…</p>;
}

export function Missing({ file }: { file: string }) {
  return (
    <p className="empty">
      No data yet: <code>frontend/public/data/{file}</code> is missing. Run <code>python scripts/export_dashboard.py</code>, then reload.
    </p>
  );
}
