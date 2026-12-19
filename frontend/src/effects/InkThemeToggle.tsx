import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { createPortal } from "react-dom";
import { DUR, EASE } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

export type Theme = "dark" | "light";
const KEY = "token-roi-theme";

export function initialTheme(): Theme {
  try { return localStorage.getItem(KEY) === "light" ? "light" : "dark"; } catch { return "dark"; }
}
export function applyTheme(t: Theme) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem(KEY, t); } catch { /* private mode */ }
}

type Ink = { x: number; y: number; r: number; to: Theme; id: number };

/** Light/dark toggle: the new theme spreads out from the button like ink (scale), then the page swaps under it. */
export function InkThemeToggle({ theme, setTheme }: { theme: Theme; setTheme: (t: Theme) => void }) {
  const reduced = useReducedMotion();
  const [ink, setInk] = useState<Ink | null>(null);
  const next: Theme = theme === "dark" ? "light" : "dark";

  const click = (e: React.MouseEvent<HTMLButtonElement>) => {
    if (reduced || ink) { applyTheme(next); setTheme(next); return; }
    const b = e.currentTarget.getBoundingClientRect();
    const x = b.left + b.width / 2, y = b.top + b.height / 2;
    const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    setInk({ x, y, r, to: next, id: Date.now() });
  };

  return (
    <>
      <button type="button" className="icon-btn" aria-label={`Switch to ${next} theme`} onClick={click}>
        <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
          <circle cx="9" cy="9" r="7" fill="none" stroke="currentColor" strokeWidth="1.6" />
          <path d="M9 2a7 7 0 0 1 0 14z" fill="currentColor" />
        </svg>
      </button>
      {createPortal(
        <AnimatePresence>
          {ink && (
            <motion.div
              key={ink.id}
              aria-hidden="true"
              className="ink"
              data-ink={ink.to}
              style={{ left: ink.x - ink.r, top: ink.y - ink.r, width: ink.r * 2, height: ink.r * 2 }}
              initial={{ scale: 0, opacity: 1 }}
              animate={{ scale: 1 }}
              exit={{ opacity: 0, transition: { duration: DUR.fast, ease: EASE } }}
              transition={{ duration: DUR.slow, ease: EASE }}
              onAnimationComplete={() => { applyTheme(ink.to); setTheme(ink.to); setInk(null); }}
            />
          )}
        </AnimatePresence>,
        document.body,
      )}
    </>
  );
}
