import { animate, motion, useMotionValue } from "motion/react";
import { useLayoutEffect, useRef, useState, type PointerEvent } from "react";
import { DUR, EASE, SPRING } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

const H = 28;
const PAD = 4;

/**
 * Small trend line next to a key number.
 * - Draws in left to right once (pathLength) on first render.
 * - New values (e.g. reasoning toggled) move the line and dot on the shared spring, no redraw.
 * - Hover: guide line, dot on the nearest point, tooltip that glides between points.
 * `domain` fixes the y scale so two series (reasoning off/on) share one scale.
 */
export function Sparkline({ values, labels, active, format, label, domain }: {
  values: number[]; labels: string[]; active: number; format: (v: number) => string; label: string; domain: [number, number];
}) {
  const reduced = useReducedMotion();
  const box = useRef<HTMLDivElement>(null);
  const tip = useRef<HTMLSpanElement>(null);
  const w = useWidth(box);
  const [hover, setHover] = useState<number | null>(null);
  const last = useRef(0);
  const shown = useRef(false);
  const gx = useMotionValue(0), gy = useMotionValue(0), tx = useMotionValue(0);

  const [lo, hi] = domain;
  const px = (i: number) => PAD + (i * (w - 2 * PAD)) / Math.max(1, values.length - 1);
  const py = (v: number) => (hi === lo ? H / 2 : PAD + (1 - (v - lo) / (hi - lo)) * (H - 2 * PAD));
  const d = values.map((v, i) => `${i ? "L" : "M"}${px(i).toFixed(2)} ${py(v).toFixed(2)}`).join(" ");

  if (hover != null) last.current = hover;
  const idx = hover ?? last.current;

  useLayoutEffect(() => {
    if (hover == null || !w) { shown.current = false; return; }
    const x = px(hover), y = py(values[hover]);
    const tw = tip.current?.offsetWidth ?? 0;
    const t = Math.max(0, Math.min(w - tw, x - tw / 2));
    if (!shown.current || reduced) { gx.jump(x); gy.jump(y); tx.jump(t); shown.current = true; return; }
    animate(gx, x, SPRING); animate(gy, y, SPRING); animate(tx, t, SPRING);
  }, [hover, w, values.join()]); // eslint-disable-line react-hooks/exhaustive-deps

  const move = (e: PointerEvent) => {
    if (e.pointerType === "touch" || !box.current || !w) return;
    const x = e.clientX - box.current.getBoundingClientRect().left;
    let best = 0;
    values.forEach((_, i) => { if (Math.abs(px(i) - x) < Math.abs(px(best) - x)) best = i; });
    setHover(best);
  };

  const fade = { duration: reduced ? 0 : DUR.fast, ease: EASE };
  return (
    <div ref={box} className="spark" role="img" onPointerMove={move} onPointerLeave={() => setHover(null)}
      aria-label={`${label} by context level: ${labels.map((l, i) => `${l} ${format(values[i])}`).join(", ")}`}>
      {w > 0 && (
        <svg width={w} height={H} aria-hidden="true" style={{ overflow: "visible", display: "block" }}>
          <motion.path className="spark-line" fill="none" strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round"
            initial={reduced ? false : { pathLength: 0, d }}
            animate={{ pathLength: 1, d }}
            transition={reduced ? { duration: 0 } : { d: SPRING, pathLength: { duration: 0.5, ease: EASE, delay: 0.15 } }} />
          <motion.g style={{ x: gx }} initial={false} animate={{ opacity: hover == null ? 0 : 1 }} transition={fade}>
            <line className="spark-guide" x1={0} x2={0} y1={-2} y2={H + 2} />
          </motion.g>
          <motion.circle className="spark-hover" r={3} style={{ x: gx, y: gy }} initial={false}
            animate={{ opacity: hover == null ? 0 : 1 }} transition={fade} />
          <motion.circle className="spark-dot" r={3.5} initial={false}
            animate={{ x: px(active), y: py(values[active]) }} transition={reduced ? { duration: 0 } : SPRING} />
        </svg>
      )}
      <motion.span ref={tip} className="spark-tip" aria-hidden="true" style={{ x: tx }} initial={false}
        animate={{ opacity: hover == null ? 0 : 1 }} transition={fade}>
        {labels[idx]} · {format(values[idx])}
      </motion.span>
    </div>
  );
}

function useWidth(ref: React.RefObject<HTMLElement | null>) {
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    setW(el.clientWidth);
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => setW(el.clientWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return w;
}
