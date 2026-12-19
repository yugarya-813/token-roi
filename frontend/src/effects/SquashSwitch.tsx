import { motion } from "motion/react";
import { DUR, EASE } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

/** Toggle squash: the knob stretches while it slides, then lands round. */
export function SquashSwitch({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  const reduced = useReducedMotion();
  return (
    <button type="button" role="switch" aria-checked={checked} className="switch" data-on={checked || undefined}
      onClick={() => onChange(!checked)}>
      <span className="switch-track" aria-hidden="true">
        <motion.span
          className="switch-knob"
          initial={false}
          animate={{ x: checked ? "var(--switch-travel)" : 0, scaleX: reduced ? 1 : [1, 1.45, 1] }}
          transition={reduced ? { duration: 0 } : { duration: DUR.base, ease: EASE, scaleX: { duration: DUR.base, times: [0, 0.45, 1], ease: EASE } }}
          style={{ originX: checked ? 1 : 0 }}
        />
      </span>
      <span className="switch-label">{label}</span>
    </button>
  );
}
