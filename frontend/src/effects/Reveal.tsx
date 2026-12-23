import { motion } from "motion/react";
import { useEffect, useRef, type ReactNode } from "react";
import { DUR, tween } from "../motion/tokens";
import { useReducedMotion } from "../motion/useReducedMotion";

const STEP = 0.05;   // stagger between siblings
const MAX = 6;       // cap the stagger so long lists never wait

/** Props for a motion element that fades up 12px once, the first time it scrolls into view. */
export function useReveal() {
  const reduced = useReducedMotion();
  return (i = 0) => reduced ? {} : {
    initial: { opacity: 0, y: 12 },
    whileInView: { opacity: 1, y: 0 },
    viewport: { once: true, amount: 0.15 },
    transition: tween(DUR.slow, Math.min(i, MAX) * STEP),
  };
}

/** A block that reveals once in view; `i` is its place in a sibling stagger. */
export function Reveal({ children, i = 0, className, as = "div" }: {
  children: ReactNode; i?: number; className?: string; as?: "div" | "section" | "header";
}) {
  const reveal = useReveal();
  const M = motion[as];
  return <M className={className} {...reveal(i)}>{children}</M>;
}

/**
 * Section reveal, CSS-driven: put the returned ref and class "rv" on a container; its children fade up
 * with a small stagger the first time any part of it scrolls into view (index.css, .rv). One observer
 * per section and no per-child motion components, so long sections stay cheap. Content is only hidden
 * inside the no-preference media query, and reduced motion marks it revealed at once.
 */
export function useRevealGroup<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const reduced = useReducedMotion();
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (reduced || typeof IntersectionObserver === "undefined") { el.dataset.revealed = ""; return; }
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) { el.dataset.revealed = ""; io.disconnect(); }
    }, { rootMargin: "0px 0px -8% 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, [reduced]);
  return ref;
}
