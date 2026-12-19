import { motion, useInView } from "motion/react";
import { useRef } from "react";
import { spring } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

/**
 * Number odometer: each digit rolls (translateY) to its new value on the shared spring (tiny overshoot).
 * trigger "change": roll whenever value changes. trigger "inView": start at zeros, roll once when seen.
 */
export function Odometer({ value, trigger = "change", active, className }: {
  value: string; trigger?: "change" | "inView"; active?: boolean; className?: string;
}) {
  const reduced = useReducedMotion();
  const ref = useRef<HTMLSpanElement>(null);
  const seen = useInView(ref, { once: true, amount: 0.6 });
  // `active` lets a parent (e.g. a chart) start every odometer it holds at once
  const live = trigger === "change" || (active ?? seen) || reduced;
  const chars = value.split("");
  return (
    <span ref={ref} className={`odo ${className ?? ""}`} aria-label={value} role="text">
      {chars.map((ch, i) => {
        const key = chars.length - i; // key from the right so units stay put when the length changes
        if (!/\d/.test(ch)) return <span key={`s${key}`} aria-hidden="true" className="odo-sym">{ch}</span>;
        const d = live ? Number(ch) : 0;
        return (
          <span key={`d${key}`} aria-hidden="true" className="odo-cell">
            <span className="odo-sizer">0</span>
            <motion.span
              className="odo-col"
              initial={false}
              animate={{ y: `${-d * 10}%` }}
              transition={reduced ? { duration: 0 } : spring(trigger === "inView" ? i * 0.03 : 0)}
            >
              {DIGITS}
            </motion.span>
          </span>
        );
      })}
    </span>
  );
}

const DIGITS = "0123456789".split("").map((n) => <span key={n}>{n}</span>);
