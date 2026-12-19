import "@testing-library/jest-dom/vitest";

// jsdom lacks these browser APIs; tests opt into reduced motion with setReducedMotion(true)
let reduced = false;
export function setReducedMotion(v: boolean) { reduced = v; }
Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: (q: string) => ({
    matches: q.includes("prefers-reduced-motion") ? reduced : q.includes("pointer: fine"),
    media: q, onchange: null, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {}, dispatchEvent: () => false,
  }),
});
class IO { constructor(private cb: IntersectionObserverCallback) {} observe(el: Element) { queueMicrotask(() => this.cb([{ isIntersecting: true, target: el, intersectionRatio: 1 } as IntersectionObserverEntry], this as unknown as IntersectionObserver)); } unobserve() {} disconnect() {} takeRecords() { return []; } root = null; rootMargin = ""; thresholds = []; }
class RO { observe() {} unobserve() {} disconnect() {} }
Object.assign(window, { IntersectionObserver: IO, ResizeObserver: RO });
HTMLCanvasElement.prototype.getContext = (() => null) as never;
