import { motion } from "motion/react";
import { spring, tween } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

/**
 * Predicted vs actual on one shared scale: two bars that grow from zero (scaleX, shared spring),
 * the predicted bar carrying its range as a faint band that fades in after.
 */
export function CompareBars({ label, predicted, lo, hi, actual, fmt, inRange }: {
  label: string; predicted: number; lo: number; hi: number; actual: number; fmt: (x: number) => string; inRange: boolean;
}) {
  const reduced = useReducedMotion();
  const top = Math.max(hi, actual, predicted) * 1.08 || 1;
  const p = (x: number) => `${(x / top) * 100}%`;
  const grow = (d: number) => reduced ? { initial: false as const } : { initial: { scaleX: 0 }, animate: { scaleX: 1 }, transition: spring(d) };
  return (
    <div className="cmp" role="img"
      aria-label={`${label}: predicted ${fmt(predicted)} (range ${fmt(lo)} to ${fmt(hi)}), actual ${fmt(actual)}, ${inRange ? "inside" : "outside"} the range`}>
      <span className="cmp-title" aria-hidden="true">{label}<em>{inRange ? "inside the range" : "outside the range"}</em></span>
      <span className="cmp-k" aria-hidden="true">Predicted</span>
      <span className="cmp-track" aria-hidden="true">
        <motion.span className="cmp-band" style={{ left: p(lo), width: `calc(${p(hi)} - ${p(lo)})` }}
          initial={reduced ? false : { opacity: 0 }} animate={{ opacity: 1 }} transition={tween(0.3, 0.3)} />
        <motion.span className="cmp-bar cmp-pred" style={{ width: p(predicted) }} {...grow(0)} />
      </span>
      <span className="cmp-v num" aria-hidden="true">{fmt(predicted)}</span>
      <span className="cmp-k" aria-hidden="true">Actual</span>
      <span className="cmp-track" aria-hidden="true">
        <motion.span className="cmp-bar cmp-act" style={{ width: p(actual) }} {...grow(0.06)} />
      </span>
      <span className="cmp-v num" aria-hidden="true">{fmt(actual)}</span>
    </div>
  );
}
