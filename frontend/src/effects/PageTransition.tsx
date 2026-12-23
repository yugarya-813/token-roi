import { motion } from "motion/react";
import type { ReactNode } from "react";
import { DUR, tween } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

/**
 * Route enter: a short fade and 8px rise when the path changes. Enter only, so navigation is never
 * held back by an exit, and transform/opacity only, so nothing shifts. Keyed by the caller on pathname.
 */
export function PageTransition({ children }: { children: ReactNode }) {
  const reduced = useReducedMotion();
  return (
    <motion.div initial={reduced ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={tween(DUR.base)}>
      {children}
    </motion.div>
  );
}
