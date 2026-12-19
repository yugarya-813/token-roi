# UI motion

Motion rules for the site, and effects saved for screens that aren't built yet.

## Rules (every effect)
- One small reusable component per effect, in `frontend/src/effects/`.
- Animate transform and opacity only. Durations 150-400 ms. One shared easing,
  `cubic-bezier(0.2, 0.7, 0.2, 1)`, from `frontend/src/motion/tokens.ts` (`EASE`, `DUR`, `tween`).
  Documented exception: `CheckDraw` draws SVG strokes with `pathLength`.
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
| Number odometer | `Odometer` | hero readouts; results (once in view) |
| Checkmark draw | `CheckDraw` | "Worth it" verdict |
| Magnetic button (one button only) | `MagneticButton` | hero "See the results" |
| Cursor token particles | `TokenParticles` | hero only; off for reduced motion and touch |
| Dark-mode ink wipe | `InkThemeToggle` | nav |
| Origin-aware menu | `OriginMenu` | mobile nav |
| Skeleton handoff | `SkeletonHandoff` | results chart |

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
