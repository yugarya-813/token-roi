import { useEffect, useRef, type RefObject } from "react";
import { useReducedMotion } from "../motion/useReducedMotion";

type P = { x: number; y: number; vx: number; vy: number; born: number; life: number; w: number };

const MAX = 48;          // particle cap keeps each frame cheap
const LIFE_MS = [380, 620];
const STATS_SIZE = 600;

declare global {
  interface Window { __tokenParticles?: { frames: number[] } }
}

/**
 * Small token-like chips that shed from the cursor inside `area`.
 * Canvas never takes pointer events. Spawns only on pointer move, stops its frame loop when empty,
 * pauses while the tab is hidden or the area is off-screen, and is off for reduced motion and touch.
 * Per-frame draw times (ms) go to window.__tokenParticles.frames for measurement.
 */
export function TokenParticles({ area }: { area: RefObject<HTMLElement | null> }) {
  const reduced = useReducedMotion();
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const host = area.current, cv = canvas.current;
    if (!host || !cv || reduced || !window.matchMedia("(pointer: fine)").matches) return;
    const ctx = cv.getContext("2d");
    if (!ctx) return;
    const stats = (window.__tokenParticles ??= { frames: [] });
    const ps: P[] = [];
    let raf = 0, visible = true, color = "#f2a93b", lastSpawn = 0, w = 0, h = 0, dpr = 1;

    const readColor = () => { color = getComputedStyle(host).getPropertyValue("--particle").trim() || color; };
    const size = () => {
      dpr = Math.min(2, window.devicePixelRatio || 1);
      w = host.clientWidth; h = host.clientHeight;
      cv.width = w * dpr; cv.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const frame = (now: number) => {
      const t0 = performance.now();
      ctx.clearRect(0, 0, w, h);
      ctx.fillStyle = color;
      for (let i = ps.length - 1; i >= 0; i--) {
        const p = ps[i], age = (now - p.born) / p.life;
        if (age >= 1) { ps.splice(i, 1); continue; }
        p.x += p.vx; p.y += p.vy; p.vy += 0.02;
        ctx.globalAlpha = (1 - age) * 0.7;
        ctx.fillRect(p.x, p.y, p.w, 3);
      }
      ctx.globalAlpha = 1;
      const f = stats.frames; f.push(performance.now() - t0); if (f.length > STATS_SIZE) f.shift();
      raf = ps.length && visible ? requestAnimationFrame(frame) : 0;
      if (!raf) ctx.clearRect(0, 0, w, h);
    };
    const kick = () => { if (!raf && visible && ps.length) raf = requestAnimationFrame(frame); };
    const move = (e: PointerEvent) => {
      if (!visible || e.pointerType !== "mouse") return;
      const now = performance.now();
      if (now - lastSpawn < 16) return;
      lastSpawn = now;
      const r = host.getBoundingClientRect();
      const n = Math.min(2, MAX - ps.length);
      for (let i = 0; i < n; i++) {
        ps.push({ x: e.clientX - r.left, y: e.clientY - r.top, vx: (Math.random() - 0.5) * 1.2, vy: -0.4 - Math.random() * 0.6,
          born: now, life: LIFE_MS[0] + Math.random() * (LIFE_MS[1] - LIFE_MS[0]), w: 4 + ((Math.random() * 3) | 0) * 3 });
      }
      kick();
    };
    const pause = () => { visible = !document.hidden && onScreen; if (!visible && raf) { cancelAnimationFrame(raf); raf = 0; ps.length = 0; ctx.clearRect(0, 0, w, h); } };
    let onScreen = true;
    const io = new IntersectionObserver(([e]) => { onScreen = e.isIntersecting; pause(); });
    const ro = new ResizeObserver(size);
    const mo = new MutationObserver(readColor);

    size(); readColor();
    io.observe(host); ro.observe(host);
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    host.addEventListener("pointermove", move, { passive: true });
    document.addEventListener("visibilitychange", pause);
    return () => {
      cancelAnimationFrame(raf); io.disconnect(); ro.disconnect(); mo.disconnect();
      host.removeEventListener("pointermove", move); document.removeEventListener("visibilitychange", pause);
    };
  }, [area, reduced]);

  return <canvas ref={canvas} aria-hidden="true" className="particles" />;
}
