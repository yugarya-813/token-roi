import { motion, useInView } from "motion/react";
import { useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { frontier } from "../data/frontier";
import { placeLabels } from "../data/labels";
import { fmtUsd, pyRound } from "../data/policy";
import { slugName } from "../data/questions";
import type { BudgetSetup } from "../data/summary";
import { EASE, tween } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

const pct = (x: number) => `${pyRound(x * 100)}%`;
const CHAR = 8.5, LINE = 15; // one 12px Martian Mono character, and a label's height

/**
 * Est. $ per 100 questions against accuracy, one dot per setup with its 95% range. The line joins the setups
 * no other setup beats on both (frontier() in scripts/analyze.py); the rest are faded. The line draws in once,
 * the first time it is seen. Hover, tap or Tab to a dot for its numbers; the same numbers are in the table below.
 */
export function CostScatter({ setups }: { setups: BudgetSetup[] }) {
  const reduced = useReducedMotion();
  const box = useRef<HTMLDivElement>(null);
  const seen = useInView(box, { once: true, amount: 0.35 });
  const w = useWidth(box);
  const [on, setOn] = useState<number | null>(null);

  const { rows, front, beaten } = useMemo(() => {
    const rows = setups.map((s) => ({ ...s, name: slugName(s.setup), short: s.setup.replace("-", " "), usd: s.est_usd * 100, acc: s.right / s.n }));
    return { rows, ...frontier(rows) };
  }, [setups]);
  const isFront = (name: string) => !(name in beaten);

  const narrow = w < 560, r = narrow ? 5 : 6;
  const h = narrow ? 380 : 460;
  const m = { left: 42, right: 12, top: 36, bottom: 52 };
  const maxX = Math.ceil(Math.max(...rows.map((p) => p.usd)) * 10) / 10;
  const x = (usd: number) => m.left + (usd / maxX) * (w - m.left - m.right);
  const y = (acc: number) => m.top + (1 - acc) * (h - m.top - m.bottom);
  const step = narrow ? 0.2 : 0.1;
  const ticks = Array.from({ length: Math.floor(maxX / step + 1e-9) + 1 }, (_, i) => i * step);

  // the line's setups are placed first, so they get the closest spots
  const labels = useMemo(() => {
    const order = [...rows].sort((a, b) => Number(isFront(b.name)) - Number(isFront(a.name)));
    const spots = placeLabels(order.map((p) => ({ x: x(p.usd), y: y(p.acc), r, w: p.short.length * CHAR, h: LINE, range: [y(p.hi), y(p.lo)] })),
      { x: m.left + 3, y: 15, w: w - m.left - 3, h: h - m.bottom - 17 },
      front.map((p): [number, number] => [x(p.usd), y(p.acc)]));
    return rows.map((p) => spots[order.indexOf(p)]);
  }, [rows, w]); // eslint-disable-line react-hooks/exhaustive-deps

  const nearest = (e: PointerEvent) => {
    const b = box.current!.getBoundingClientRect(), px = e.clientX - b.left, py = e.clientY - b.top;
    let best = 0, dist = Infinity;
    rows.forEach((p, i) => { const d = Math.hypot(x(p.usd) - px, y(p.acc) - py); if (d < dist) { dist = d; best = i; } });
    setOn(dist < 44 ? best : null);
  };

  const go = reduced || seen;
  const path = front.map((p, i) => `${i ? "L" : "M"}${x(p.usd).toFixed(1)} ${y(p.acc).toFixed(1)}`).join(" ");
  const names = front.map((p) => p.name);
  return (
    <>
      <div ref={box} className="scatter" style={{ minHeight: h }}>
        {w > 0 && (
          <svg width={w} height={h} role="group" aria-label={`Est. $ per 100 questions against accuracy for ${rows.length} setups. The same numbers are in the table below.`}
            onPointerMove={nearest} onPointerDown={nearest} onPointerLeave={(e) => { if (e.pointerType !== "touch") setOn(null); }}>
            <g aria-hidden="true">
              {[0, 0.25, 0.5, 0.75, 1].map((a) => (
                <g key={a}><line className="sc-grid" x1={m.left} x2={w - m.right} y1={y(a)} y2={y(a)} />
                  <text className="sc-axis" x={m.left - 8} y={y(a) + 4} textAnchor="end">{pct(a)}</text></g>
              ))}
              {ticks.map((t) => <text key={t} className="sc-axis" x={x(t)} y={h - m.bottom + 20} textAnchor="middle">${t.toFixed(1)}</text>)}
              <text className="sc-axis" x={m.left} y={h - 8}>Est. $ per 100 questions</text>
              <text className="sc-axis" x={0} y={10}>Accuracy</text>
              <motion.path className="sc-line" d={path} initial={reduced ? false : { pathLength: 0 }} animate={{ pathLength: go ? 1 : 0 }}
                transition={reduced ? { duration: 0 } : { duration: 0.5, ease: EASE, delay: 0.1 }} />
            </g>
            {rows.map((p, i) => {
              const l = labels[i], cx = x(p.usd), cy = y(p.acc);
              const lx = Math.max(l.x, Math.min(cx, l.x + l.w)), ly = Math.max(l.y, Math.min(cy, l.y + l.h));
              const far = Math.hypot(lx - cx, ly - cy) > r + 8;
              return (
                <motion.g key={p.setup} className="sc-point" data-setup={p.setup} data-front={isFront(p.name) || undefined} data-on={on === i || undefined}
                  tabIndex={0} role="img" onFocus={() => setOn(i)} onBlur={() => setOn(null)}
                  aria-label={`${p.name}: est. ${fmtUsd(p.usd)} per 100 questions, ${pct(p.acc)} right (95% range ${pct(p.lo)} to ${pct(p.hi)}, n = ${p.n}). ${isFront(p.name) ? "On the line: no setup beats it on both." : `Beaten by ${beaten[p.name]}.`}`}
                  initial={reduced ? false : { opacity: 0 }} animate={{ opacity: go ? 1 : 0 }} transition={reduced ? { duration: 0 } : tween(0.3, 0.05 * i)}>
                  <line className="sc-range" x1={cx} x2={cx} y1={y(p.hi)} y2={y(p.lo)} />
                  {far && <line className="sc-lead" x1={cx} y1={cy} x2={lx} y2={ly} />}
                  <circle className="sc-dot" cx={cx} cy={cy} r={r} />
                  <circle className="sc-ring" cx={cx} cy={cy} r={r + 4} />
                  <text className="sc-label" x={l.x} y={l.y + 11.5}>{p.short}</text>
                </motion.g>
              );
            })}
          </svg>
        )}
        {on != null && <Tip key={on} w={w} x={x(rows[on].usd)} y={y(rows[on].acc)}>
          <b>{rows[on].name}</b>est. {fmtUsd(rows[on].usd)} / 100 q
          <br />{pct(rows[on].acc)} right, n = {rows[on].n}
          <span>95% range {pct(rows[on].lo)}–{pct(rows[on].hi)}</span>
          <span>{isFront(rows[on].name) ? "On the line" : `Beaten by ${beaten[rows[on].name]}`}</span>
        </Tip>}
      </div>
      <ul className="sc-key">
        <li><svg viewBox="0 0 26 12" aria-hidden="true"><path className="sc-line" d="M1 6h24" /><circle cx="13" cy="6" r="4.5" fill="var(--accent-text)" /></svg>Not beaten on both</li>
        <li><svg viewBox="0 0 26 12" aria-hidden="true"><circle className="sc-dot" cx="13" cy="6" r="4.5" /></svg>Beaten by another setup</li>
        <li><svg viewBox="0 0 26 12" aria-hidden="true"><path className="sc-range" d="M13 0v12" /></svg>95% range</li>
        <li>on / off = reasoning</li>
      </ul>
      <p className="sc-say">No other setup is both cheaper and more accurate than {names.slice(0, -1).join(", ")} or {names.at(-1)}. Being on
        the line doesn't make a gain real: the 95% ranges show which gaps could be noise.</p>
      <details className="sc-data">
        <summary>Show the same numbers as a table</summary>
        <div className="table-scroll">
          <table className="dtable compact">
            <thead><tr><th scope="col">Setup</th><th scope="col" className="r">Est. $ / 100 q</th><th scope="col" className="r">Accuracy</th>
              <th scope="col" className="r">95% range</th><th scope="col" className="r">n</th><th scope="col">Beaten by</th></tr></thead>
            <tbody>{rows.map((p) => (
              <tr key={p.setup}><th scope="row">{p.name}</th><td className="r num">{fmtUsd(p.usd)}</td><td className="r num">{pct(p.acc)}</td>
                <td className="r num">{pct(p.lo)}–{pct(p.hi)}</td><td className="r num">{p.n}</td><td>{beaten[p.name] ?? "None: on the line"}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </details>
    </>
  );
}

/** Tooltip beside its dot, kept inside the chart. The dot's own label carries the same text for screen readers. */
function Tip({ w, x, y, children }: { w: number; x: number; y: number; children: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
  useLayoutEffect(() => {
    const { offsetWidth: tw, offsetHeight: th } = ref.current!;
    const right = x + 18 + tw <= w;
    setAt({ x: right ? x + 18 : Math.max(0, x - 18 - tw), y: Math.max(0, y - th / 2) });
  }, [x, y, w]);
  return <div ref={ref} className="sc-tip" aria-hidden="true" style={{ transform: `translate(${at?.x ?? 0}px, ${at?.y ?? 0}px)`, visibility: at ? "visible" : "hidden" }}>{children}</div>;
}

function useWidth(ref: React.RefObject<HTMLElement | null>) {
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => setW(el.clientWidth);
    read();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return w;
}
