import { motion, useInView } from "motion/react";
import { useRef, type ReactNode } from "react";
import { DUR, EASE } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

/**
 * Skeleton handoff: a static skeleton waits; once data is ready and the block is in view, one shimmer
 * band sweeps across and its edge uncovers the real content (paired translateX wipe). Runs once.
 */
export function SkeletonHandoff({ ready, skeleton, children, label }: { ready: boolean; skeleton: ReactNode; children: ReactNode; label: string }) {
  const reduced = useReducedMotion();
  const ref = useRef<HTMLDivElement>(null);
  const seen = useInView(ref, { once: true, amount: 0.35 });
  const go = ready && (seen || reduced);
  const t = { duration: reduced ? 0 : DUR.slow, ease: EASE };
  return (
    <div ref={ref} className="handoff" aria-busy={!go} aria-label={go ? undefined : label}>
      <motion.div className="handoff-skel" aria-hidden="true" initial={false} animate={{ opacity: go ? 0 : 1 }}
        transition={{ duration: reduced ? 0 : DUR.fast, delay: reduced ? 0 : DUR.slow }}>
        {skeleton}
      </motion.div>
      <motion.div className="handoff-clip" initial={false} animate={{ x: go ? "0%" : "-101%" }} transition={t}>
        <motion.div initial={false} animate={{ x: go ? "0%" : "101%" }} transition={t}>
          {ready && children}
        </motion.div>
      </motion.div>
      {!reduced && (
        <motion.div className="handoff-band" aria-hidden="true" initial={false}
          animate={go ? { x: ["-10%", "100%"], opacity: [1, 0] } : { x: "-10%", opacity: 0 }}
          transition={{ duration: DUR.slow, ease: EASE, opacity: { duration: DUR.slow, times: [0.8, 1] } }} />
      )}
    </div>
  );
}
