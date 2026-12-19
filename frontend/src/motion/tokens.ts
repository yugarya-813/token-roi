/**
 * Shared motion settings for every effect on the site.
 * Durations stay inside 200-500 ms. Transform and opacity only, except the documented
 * SVG exceptions in docs/ui-motion.md (stroke draw, sparkline shape).
 */
export const EASE = [0.2, 0.7, 0.2, 1] as const;
export const DUR = { fast: 0.2, base: 0.25, slow: 0.4 } as const;
export const EASE_CSS = `cubic-bezier(${EASE.join(",")})`;

export const tween = (duration: number = DUR.base, delay = 0) => ({ type: "tween" as const, ease: EASE, duration, delay });

/**
 * The one spring for value changes, bars, meters and the sparkline dot:
 * about 2.5% overshoot, settled well inside 500 ms (checked in tests/motion.test.ts). Never wobbly.
 */
export const SPRING = { type: "spring" as const, visualDuration: 0.35, bounce: 0.24 };
export const spring = (delay = 0) => ({ ...SPRING, delay });
