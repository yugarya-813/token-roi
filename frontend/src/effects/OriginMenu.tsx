import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { DUR, EASE } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

/** Mobile menu that grows out of the exact button that opened it. */
export function OriginMenu({ children, label = "Menu" }: { children: (close: () => void) => ReactNode; label?: string }) {
  const reduced = useReducedMotion();
  const [origin, setOrigin] = useState<{ x: number; y: number } | null>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const close = () => { setOrigin(null); btn.current?.focus(); };

  useEffect(() => {
    if (!origin) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && close();
    addEventListener("keydown", esc);
    return () => removeEventListener("keydown", esc);
  }, [origin]);

  return (
    <>
      <button ref={btn} type="button" className="icon-btn menu-btn" aria-expanded={!!origin} aria-controls="mobile-menu"
        aria-label={origin ? "Close menu" : label}
        onClick={(e) => {
          if (origin) return close();
          const r = e.currentTarget.getBoundingClientRect();
          setOrigin({ x: r.left + r.width / 2, y: r.top + r.height / 2 });
        }}>
        <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
          {origin ? <path d="M5 5l10 10M15 5L5 15" stroke="currentColor" strokeWidth="1.8" />
            : <path d="M3 6h14M3 10h14M3 14h9" stroke="currentColor" strokeWidth="1.8" />}
        </svg>
      </button>
      <AnimatePresence>
        {origin && (
          <motion.div
            id="mobile-menu"
            className="mobile-menu"
            style={{ transformOrigin: `${origin.x}px ${origin.y}px` }}
            initial={reduced ? { opacity: 1 } : { opacity: 0, scale: 0.6 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={reduced ? { opacity: 0, transition: { duration: 0 } } : { opacity: 0, scale: 0.6 }}
            transition={{ duration: DUR.base, ease: EASE }}
          >
            <button type="button" className="icon-btn menu-close" aria-label="Close menu" onClick={close}>
              <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><path d="M5 5l10 10M15 5L5 15" stroke="currentColor" strokeWidth="1.8" /></svg>
            </button>
            {children(close)}
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
