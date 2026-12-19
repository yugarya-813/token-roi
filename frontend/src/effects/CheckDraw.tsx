import { motion } from "motion/react";
import { DUR, EASE } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

/**
 * "Worth it" mark: the circle closes, then the tick draws. Replays when `play` changes.
 * Uses SVG pathLength (stroke drawing), the one non-transform property this effect needs.
 */
export function CheckDraw({ play, size = 28 }: { play: string; size?: number }) {
  const reduced = useReducedMotion();
  const t = (delay: number, duration: number) => (reduced ? { duration: 0 } : { duration, delay, ease: EASE });
  return (
    <svg key={play} width={size} height={size} viewBox="0 0 28 28" aria-hidden="true" className="check">
      <motion.circle cx="14" cy="14" r="12" fill="none" stroke="currentColor" strokeWidth="2"
        initial={{ pathLength: reduced ? 1 : 0, rotate: -90 }} animate={{ pathLength: 1 }} transition={t(0, DUR.base)}
        style={{ originX: "50%", originY: "50%" }} />
      <motion.path d="M8.5 14.5l3.8 3.8 7.2-8" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"
        initial={{ pathLength: reduced ? 1 : 0 }} animate={{ pathLength: 1 }} transition={t(DUR.base, DUR.fast)} />
    </svg>
  );
}
