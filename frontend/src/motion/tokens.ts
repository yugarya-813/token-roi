/** One shared easing and three durations for every effect on the site. Transform and opacity only. */
export const EASE = [0.2, 0.7, 0.2, 1] as const;
export const DUR = { fast: 0.15, base: 0.25, slow: 0.4 } as const;
export const EASE_CSS = `cubic-bezier(${EASE.join(",")})`;

export const tween = (duration: number = DUR.base, delay = 0) => ({ type: "tween" as const, ease: EASE, duration, delay });
