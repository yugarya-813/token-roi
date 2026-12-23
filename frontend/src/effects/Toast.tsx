import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { DUR, tween } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

/**
 * One small toast at a time, fixed to the bottom of the screen (no layout shift). `stamp` changes on
 * every event; the toast slides up 8px, stays 2 s, then fades. Announced politely.
 */
export function Toast({ text, stamp }: { text: string; stamp: number }) {
  const reduced = useReducedMotion();
  const [shown, setShown] = useState(0);
  useEffect(() => {
    if (!stamp) return;
    setShown(stamp);
    const t = setTimeout(() => setShown(0), 2000);
    return () => clearTimeout(t);
  }, [stamp]);
  return (
    <div className="toast-dock" role="status" aria-live="polite">
      <AnimatePresence>
        {shown ? (
          <motion.p key="toast" className="toast"
            initial={reduced ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
            exit={reduced ? { opacity: 0, transition: { duration: 0 } } : { opacity: 0, y: 4, transition: tween(DUR.fast) }}
            transition={tween(DUR.base)}>
            {text}
          </motion.p>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
