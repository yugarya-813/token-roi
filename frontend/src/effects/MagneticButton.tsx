import { motion, useMotionValue, animate } from "motion/react";
import { useRef, type ReactNode, type PointerEvent } from "react";
import { DUR, tween } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

const PULL = 0.22;      // how far the button leans toward the cursor
const LABEL_PULL = 0.4; // the label leans a little further

/** Primary button that leans toward the cursor; its label leans further. Hero only. */
export function MagneticButton({ children, onClick, className }: { children: ReactNode; onClick?: () => void; className?: string }) {
  const reduced = useReducedMotion();
  const ref = useRef<HTMLButtonElement>(null);
  const x = useMotionValue(0), y = useMotionValue(0), lx = useMotionValue(0), ly = useMotionValue(0);
  const fine = typeof window !== "undefined" && window.matchMedia?.("(pointer: fine)").matches;
  const on = fine && !reduced;

  const move = (e: PointerEvent) => {
    if (!on || !ref.current) return;
    const r = ref.current.getBoundingClientRect();
    const dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2);
    animate(x, dx * PULL, tween(DUR.fast)); animate(y, dy * PULL, tween(DUR.fast));
    animate(lx, dx * LABEL_PULL - dx * PULL, tween(DUR.fast)); animate(ly, dy * LABEL_PULL - dy * PULL, tween(DUR.fast));
  };
  const leave = () => [x, y, lx, ly].forEach((v) => animate(v, 0, tween(DUR.base)));

  return (
    <motion.button ref={ref} type="button" className={className} style={{ x, y }} onPointerMove={move} onPointerLeave={leave} onClick={onClick}
      whileTap={reduced ? undefined : { scale: 0.97 }} transition={{ scale: tween(DUR.fast) }}>
      <motion.span style={{ x: lx, y: ly, display: "inline-flex", alignItems: "center", gap: "0.6em" }}>{children}</motion.span>
    </motion.button>
  );
}
