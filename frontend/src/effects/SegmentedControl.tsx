import { animate, motion, useMotionValue, useTransform } from "motion/react";
import { useEffect, useLayoutEffect, useRef, type KeyboardEvent } from "react";
import { DUR, tween } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

type Option = { value: string; label: string };

/**
 * Tab pill glide: the highlight's leading edge moves first and the trailing edge catches up.
 * Rendered with translateX + scaleX only (origin left), never width/left.
 */
export function SegmentedControl({ options, value, onChange, label, variant }: {
  options: Option[]; value: string; onChange: (v: string) => void; label: string;
  /** "ground": small, on the page background; "panel": small, inside a black housing panel */
  variant?: "ground" | "panel";
}) {
  const reduced = useReducedMotion();
  const wrap = useRef<HTMLDivElement>(null);
  const btns = useRef<(HTMLButtonElement | null)[]>([]);
  const left = useMotionValue(0);
  const right = useMotionValue(0);
  const width = useRef(1);
  const scaleX = useTransform(() => Math.max(0.001, (right.get() - left.get()) / width.current));
  // the pill is scaled from the full width, so its corners are widened by the same factor and stay 6px round
  const borderRadius = useTransform(() => `${6 / scaleX.get()}px / 6px`);
  const first = useRef(true);

  useLayoutEffect(() => {
    const el = btns.current[options.findIndex((o) => o.value === value)];
    if (!el || !wrap.current) return;
    width.current = wrap.current.clientWidth;
    const l = el.offsetLeft, r = el.offsetLeft + el.offsetWidth;
    if (first.current || reduced) {
      left.set(l); right.set(r); first.current = false;
      return;
    }
    const goingRight = r > right.get();
    // front edge leads, back edge follows a beat later
    animate(goingRight ? right : left, goingRight ? r : l, tween(DUR.base));
    animate(goingRight ? left : right, goingRight ? l : r, tween(DUR.base, 0.08));
  }, [value, options, reduced, left, right]);

  // re-place the pill without animation when the control's width changes (fonts, resize)
  useEffect(() => {
    const w = wrap.current;
    if (!w || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => {
      const el = btns.current[options.findIndex((o) => o.value === value)];
      if (!el) return;
      width.current = w.clientWidth;
      left.set(el.offsetLeft); right.set(el.offsetLeft + el.offsetWidth);
    });
    ro.observe(w);
    return () => ro.disconnect();
  }, [options, value, left, right]);

  const onKey = (e: KeyboardEvent) => {
    const i = options.findIndex((o) => o.value === value);
    const next = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : -1;
    if (next >= 0 && next < options.length) {
      e.preventDefault();
      onChange(options[next].value);
      btns.current[next]?.focus();
    }
  };

  return (
    <div ref={wrap} role="radiogroup" aria-label={label} onKeyDown={onKey} className={`seg${variant ? ` seg-${variant}` : ""}`}>
      <motion.span aria-hidden="true" className="seg-pill" style={{ x: left, scaleX, borderRadius, width: "100%" }} />
      {options.map((o, i) => (
        <button
          key={o.value}
          ref={(el) => { btns.current[i] = el; }}
          type="button"
          role="radio"
          aria-checked={o.value === value}
          tabIndex={o.value === value ? 0 : -1}
          className="seg-btn"
          data-active={o.value === value || undefined}
          onClick={() => onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
