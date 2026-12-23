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

// this jsdom build exposes no localStorage; Settings needs one
if (typeof window.localStorage === "undefined" || window.localStorage === null) {
  const store = new Map<string, string>();
  const ls = {
    getItem: (k: string) => (store.has(k) ? store.get(k)! : null),
    setItem: (k: string, v: string) => { store.set(k, String(v)); },
    removeItem: (k: string) => { store.delete(k); },
    clear: () => { store.clear(); },
    key: (i: number) => [...store.keys()][i] ?? null,
    get length() { return store.size; },
  };
  Object.defineProperty(window, "localStorage", { value: ls, configurable: true });
  Object.defineProperty(globalThis, "localStorage", { value: ls, configurable: true });
}
