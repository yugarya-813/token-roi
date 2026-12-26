/** Label placement for the cost vs accuracy chart: pure geometry, so tests can check it at any width. */
export type Box = { x: number; y: number; w: number; h: number };
export type Dot = { x: number; y: number; r: number; w: number; h: number; range: [number, number] };

export const hits = (a: Box, b: Box, gap = 0) =>
  a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.h + gap && b.y < a.y + a.h + gap;

/** Does the straight line from a to b pass through the box (grown by `gap`)? */
export function crosses([ax, ay]: [number, number], [bx, by]: [number, number], b: Box, gap = 0): boolean {
  let t0 = 0, t1 = 1;
  for (const [from, d, lo, hi] of [[ax, bx - ax, b.x - gap, b.x + b.w + gap], [ay, by - ay, b.y - gap, b.y + b.h + gap]]) {
    if (d === 0) { if (from < lo || from > hi) return false; continue; }
    const u = (lo - from) / d, v = (hi - from) / d;
    t0 = Math.max(t0, Math.min(u, v)); t1 = Math.min(t1, Math.max(u, v));
    if (t0 > t1) return false;
  }
  return true;
}

/**
 * One box per dot, near its dot, inside `area`, clear of every other label, every dot and `line`. Tries spots in rings
 * around the dot and takes the first one that also misses the range bars, else the one crossing the fewest.
 * Dots are placed in the order given, so the ones that matter most get the best spots.
 */
export function placeLabels(dots: Dot[], area: Box, line: [number, number][] = []): Box[] {
  const placed: Box[] = [];
  for (const d of dots) {
    let best: Box | null = null, cost = Infinity;
    for (let ring = 0; ring < 10 && cost > 0; ring++) {
      const g = d.r + 5 + ring * 9;
      const spots: [number, number][] = [
        [d.x + g, d.y - d.h / 2], [d.x + g, d.y + ring * 9], [d.x + g, d.y - d.h - ring * 9],
        [d.x - g - d.w, d.y - d.h / 2], [d.x - g - d.w, d.y + ring * 9], [d.x - g - d.w, d.y - d.h - ring * 9],
        [d.x - d.w / 2, d.y - g - d.h], [d.x - d.w / 2, d.y + g],
      ];
      for (const [x, y] of spots) {
        const b = { x, y, w: d.w, h: d.h };
        if (x < area.x || y < area.y || x + d.w > area.x + area.w || y + d.h > area.y + area.h) continue;
        if (placed.some((p) => hits(p, b, 3))) continue;
        if (dots.some((o) => hits({ x: o.x - o.r, y: o.y - o.r, w: 2 * o.r, h: 2 * o.r }, b, 2))) continue;
        if (line.some((p, i) => i > 0 && crosses(line[i - 1], p, b, 2))) continue;
        const crossed = dots.filter((o) => hits({ x: o.x - 1, y: o.range[0], w: 2, h: o.range[1] - o.range[0] }, b, 1)).length;
        const c = crossed * 10 + ring * 0.01;
        if (c < cost) { best = b; cost = c; }
        if (!crossed) { cost = 0; break; }
      }
    }
    placed.push(best ?? { x: d.x + d.r + 5, y: d.y - d.h / 2, w: d.w, h: d.h });
  }
  return placed;
}
