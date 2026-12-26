# UI motion

Motion rules for the site, and effects saved for screens that aren't built yet.

## Rules (every effect)
- One small reusable component per effect, in `frontend/src/effects/`.
- Animate transform and opacity only. Durations 200-500 ms. One shared easing,
  `cubic-bezier(0.2, 0.7, 0.2, 1)`, from `frontend/src/motion/tokens.ts` (`EASE`, `DUR`, `tween`).
- Value changes, bars, meters and the trend-line dot use the one shared spring (`SPRING`):
  about 2.5% overshoot, settled in about 440 ms, never wobbly. `frontend/tests/motion.test.ts` checks it.
- Documented SVG exceptions: `CheckDraw`, the trend-line draw-in and the cost vs accuracy line animate `pathLength`;
  the trend line's shape (`d`) moves to new values on the spring when the reasoning setting changes.
- Documented non-transform exceptions on the site pages: the Results detail opens with a `clip-path`
  reveal; the Analysis best-value row's tint draws in with `background-size` (one row, paint only).
- The tab pill's `border-radius` is corrected for its `scaleX` on every frame, so its corners stay round.
- Staggers are capped: rows and cells step 15-30 ms and stop growing after 12 steps, so a list never waits.
- No layout shift: the first render waits (at most 800 ms in all) for the three web fonts and
  `summary.json`, `main` is at least one screen tall, and the home meter reserves its trend-line and text
  space. `frontend/e2e/polish.spec.ts` checks layout shift on every page.
- Every effect has a `prefers-reduced-motion` fallback that shows the final state
  (`useReducedMotion` in `frontend/src/motion/useReducedMotion.ts`).
- Nothing loops forever. Nothing moves unless the user acted or it is the first load.
- Motion (formerly Framer Motion) is the only animation library. Ask before adding another.

## Built (landing page)
| Effect | Component | Where |
|---|---|---|
| Text decode, once on first load | `DecodeText` | hero headline |
| Tab pill glide (front edge leads) | `SegmentedControl` | context level L0-L3 |
| Toggle squash | `SquashSwitch` | reasoning on/off |
| Number odometer (spring) | `Odometer` | hero readouts; results (once in view) |
| Trend line: draw-in once, spring to new values, hover guide + dot + gliding tooltip | `Sparkline` | next to Tokens, Est. $, Chance right |
| Bars grow from the baseline once in view (spring) | `Chart` in `pages/Home.tsx` | results |
| Crosshair: guide line, dot, gliding tooltip (pointer and keyboard focus) | `useChartHover` in `pages/Home.tsx` | results bars |
| Meter fill (spring, sliding window) | `TickRule` in `pages/Home.tsx` | hero token tick rule |
| Card lift 2 px + brighter edge; press-in on controls | `.lift`, `:active` in `index.css`; `whileTap` on `MagneticButton` | ticket, route stops, stub panels; buttons |
| Checkmark draw | `CheckDraw` | "Worth it" verdict |
| Magnetic button (one button only) | `MagneticButton` | hero "See the results" |
| Dark-mode ink wipe | `InkThemeToggle` | nav |
| Origin-aware menu | `OriginMenu` | mobile nav |
| Question wall: changed tiles fill or empty in one 360 ms wave; climbs L0, L1, L2 once when seen, stops at a touch | `QuestionWall` | results |
| Skeleton handoff | `SkeletonHandoff` | results chart |

## Built (site pages)
| Effect | Component | Where |
|---|---|---|
| Route enter: fade + 8px rise, no exit | `PageTransition` | every route (`App.tsx`) |
| Page head fade-up with a small stagger | `useReveal` in `Reveal.tsx` | `PageHead` |
| Section children fade up once in view (CSS, one observer per section) | `useRevealGroup` + `.rv` | Analysis sections, Results run list, Settings panels |
| Nav underline slides to the active tab (spring, shared layout) | `Nav.tsx` | desktop nav |
| Quote numbers roll on a new question | `Odometer` | Ask quote table |
| Rows stagger in on a new question (CSS keyframes, no remount) | `.quote-table[data-round]` | Ask quote table |
| Router-pick highlight slides to its row (y + scaleY, spring) | `PickHighlight` in `components/Quote.tsx` | Ask quote table |
| Verdict ticket prints in; the stamp lands (spring) | `VerdictTicket` in `components/Quote.tsx` | Ask |
| Typed question: numbers roll and the token meter moves once per pause in typing (400 ms), never per key; no row stagger, and the ticket reprints only when its setup changes | `TypedQuote` | Ask, "Type your own" |
| Router steps 1-4 tick in like a checklist | `RouterPanel` in `pages/Ask.tsx` | Ask |
| Search results enter and leave with layout animation | `AnimatePresence` + `layout="position"` | Ask picker |
| Tab pill glide, small variants | `SegmentedControl` (`variant`) | Ask set filter, Results right/wrong, Settings block/run |
| Run detail unrolls (clip-path); SQL fades in | `Detail` in `pages/Results.tsx` | Results |
| Predicted vs actual bars grow side by side, range band fades in | `CompareBars` | Results |
| New rows stagger in (only new ones, capped) | `.rows-in` | Results run table |
| The line through the unbeaten setups draws in once (500 ms) while the dots fade in | `CostScatter` | Analysis |
| Calibration bars grow, then the ticks fade in | `pages/Analysis.tsx` | Analysis |
| Heat cells fade up row by row; best-value row tint draws in | `.rv .heat`, `.rv tr[data-pick]` | Analysis |
| Safety numbers count up once in view | `Odometer` | Analysis |
| "On this page": smooth scroll, underline slides to the section in view | `Toc` in `pages/Analysis.tsx` | Analysis |
| Changed SQL lines slide in; shared lines stay put | `SqlDiff` | Results "What changed" |
| Monthly numbers roll, cost bars grow once, the advice ticket prints in when the advice changes | `Odometer`, `pages/Budget.tsx` | Budget |
| Press on +/- ; values roll; reset rolls back | `StepBtn`, `Odometer` | Settings |
| One "Ask page updated" toast after a change | `Toast` | Settings |

## Saved for later
### Button to progress (Ask page)
The Run button becomes the progress bar for the run, then turns back into the button with the result.
Morph with a scaleX on a fill layer inside the button (origin left), label crossfade (opacity).
Progress comes from real run stages (SQL written, guard passed, query run, answer graded), never a fake timer.
Reduced motion: the label changes to "Running..." and back, with no morph.

### Toast stack (run notifications)
Notifications pile up compressed in a corner: each older toast is translated up a few pixels and
scaled down slightly behind the newest. On hover or focus the stack expands to full height (translateY).
Toasts dismiss on their own after a set time, but pause while hovered or focused. Never more than 3 visible.
Reduced motion: toasts appear and leave with opacity only.

### Hold to confirm (Settings: clear cache or run log)
Pressing and holding fills the button (scaleX on a fill layer) over about 1.2 s. When it is full, the
action runs. Letting go early drains the fill back to empty (same easing, reversed). Keyboard: hold
Space or Enter. The button names exactly what gets deleted. Reduced motion: no fill; a second press confirms.
Note: the 1.2 s hold is a deliberate exception to the 400 ms ceiling, because the duration is the safety.

### Search expand (Results page)
The search icon unrolls into a field: the field scales in from the icon's position (scaleX, origin at
the icon) while the placeholder fades in. Escape or blur with an empty field rolls it back.
Reduced motion: the field appears in place.
