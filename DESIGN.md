---
name: Token ROI Tracker
description: A working fare meter that quotes an AI data question's tokens, est. cost and chance right before it runs.
colors:
  meter-black: "#0e0d0b"
  panel-black: "#151411"
  rule-dark: "#2a2722"
  rule-strong-dark: "#3d382f"
  paper-text: "#ede6d8"
  muted-dark: "#b3ab9d"
  faint-dark: "#8f887b"
  fare-amber: "#f2a93b"
  amber-ink: "#17130c"
  paper-ground: "#efe8da"
  paper-surface: "#e6ddcc"
  rule-light: "#d2c7b3"
  rule-strong-light: "#b8ab94"
  ink: "#17140f"
  muted-light: "#4b443a"
  faint-light: "#5f574b"
  amber-text-light: "#9a5a06"
  housing: "#12110e"
  housing-rule: "#302c25"
  housing-muted: "#a9a193"
  ticket-stock-light: "#fbf8f1"
  ticket-muted: "#4f483d"
  verdict-green: "#2c7a47"
  verdict-yellow: "#8a5d00"
  verdict-red: "#a3332a"
typography:
  display:
    fontFamily: "Big Shoulders Display Variable, Arial Narrow, sans-serif"
    fontSize: "clamp(56px, 9.2vw, 96px)"
    fontWeight: 800
    lineHeight: 0.88
    letterSpacing: "-0.015em"
  headline:
    fontFamily: "Big Shoulders Display Variable, Arial Narrow, sans-serif"
    fontSize: "clamp(40px, 5.4vw, 72px)"
    fontWeight: 800
    lineHeight: 0.92
  verdict:
    fontFamily: "Big Shoulders Display Variable, Arial Narrow, sans-serif"
    fontSize: "40px"
    fontWeight: 800
    lineHeight: 0.95
    letterSpacing: "-0.01em"
  title:
    fontFamily: "Big Shoulders Display Variable, Arial Narrow, sans-serif"
    fontSize: "28px"
    fontWeight: 800
    lineHeight: 1
  readout:
    fontFamily: "Martian Mono Variable, ui-monospace, monospace"
    fontSize: "clamp(30px, 3.6vw, 54px)"
    fontWeight: 500
    lineHeight: 1
    letterSpacing: "-0.03em"
    fontFeature: "tnum"
  body:
    fontFamily: "Schibsted Grotesk Variable, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.5
  body-lead:
    fontFamily: "Schibsted Grotesk Variable, system-ui, sans-serif"
    fontSize: "18px"
    fontWeight: 400
    lineHeight: 1.55
  label:
    fontFamily: "Martian Mono Variable, ui-monospace, monospace"
    fontSize: "11px"
    fontWeight: 400
    letterSpacing: "0.12em"
  button:
    fontFamily: "Big Shoulders Display Variable, Arial Narrow, sans-serif"
    fontSize: "20px"
    fontWeight: 800
    letterSpacing: "0.02em"
rounded:
  hairline: "2px"
  ticket: "4px"
  tab: "6px"
  control: "8px"
  housing: "14px"
  pill: "999px"
spacing:
  page-pad: "clamp(20px, 4.4vw, 64px)"
  section: "clamp(72px, 9vw, 128px)"
  meter-cell: "24px 26px 22px"
  stack-sm: "12px"
  stack-md: "24px"
  stack-lg: "48px"
components:
  button-primary:
    backgroundColor: "{colors.fare-amber}"
    textColor: "{colors.amber-ink}"
    typography: "{typography.button}"
    rounded: "{rounded.pill}"
    padding: "16px 28px"
  meter:
    backgroundColor: "{colors.housing}"
    textColor: "{colors.paper-text}"
    rounded: "{rounded.housing}"
  meter-cell:
    padding: "{spacing.meter-cell}"
  segmented-control:
    rounded: "{rounded.control}"
    padding: "3px"
  segmented-pill:
    backgroundColor: "{colors.fare-amber}"
    textColor: "{colors.amber-ink}"
    rounded: "{rounded.tab}"
  switch-track:
    backgroundColor: "{colors.housing-rule}"
    rounded: "{rounded.pill}"
    width: "56px"
    height: "30px"
  switch-track-on:
    backgroundColor: "{colors.fare-amber}"
  fare-ticket:
    backgroundColor: "{colors.paper-text}"
    textColor: "{colors.ink}"
    rounded: "{rounded.ticket}"
    padding: "22px 24px 26px"
  icon-button:
    rounded: "{rounded.pill}"
    size: "40px"
  progress-tag:
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "8px 14px"
---

# Design System: Token ROI Tracker

## Overview
**Creative North Star: "The Fare Meter"**

Every data question gets a fare quote before the ride. The site is built as a working taxi fare meter and its printed ticket: a matte black housing with tariff buttons, a flag switch and drum-digit readouts, and a thermal ticket on paper stock that prints the verdict. Nothing is decorative. Each part is a meter part, and each number on it comes from a logged run.

The meter housing stays black in both themes. Dark is the default: the page is the cab at night, with warm paper-white text and one amber light. In the light theme the ticket's paper becomes the ground and the housing reads as a block of ink on it. Amber means "this is the active tariff, the thing you act on, or the meter is counting." It is never used as decoration.

Layout is left-aligned and organized along one meter rule: a hairline row of token ticks under the readouts, and the same line idea reappears as the route of four stops in "How a quote is made" and as the rows of the results chart. The owner's confirmed rejections hold: no purple or blue gradient backgrounds, no glassmorphism cards, no emoji icons, no centered-everything layouts, no hype copy, no 3D.

**Key Characteristics:**
- Condensed uppercase display caps for every heading; monospaced tabular figures for every measured number and label.
- One accent (fare amber); green, yellow and red appear only as verdict tones on the ticket.
- Black meter housing in both themes; the theme swaps the ground around it.
- Flat surfaces separated by hairline rules; the ticket is the only object that casts a shadow.
- Motion is mechanical and user-triggered: drums roll, pills glide, tickets feed. See `docs/ui-motion.md`.

## Colors
A night-cab palette: warm blacks, paper off-white, and a single amber meter light.

### Primary
- **Fare Amber** (#f2a93b): the active tariff pill, the primary button, the reasoning switch when on, lit token ticks, the final route stop, the "reasoning on" chart bars, text selection and the focus ring. Text on amber is always **Amber Ink** (#17130c).
- **Amber Text, light theme** (#9a5a06): amber used as text on the paper ground (the headline's accent word, the brand's "ROI").

### Neutral
- **Meter Black** (#0e0d0b): the dark-theme page ground.
- **Panel Black** (#151411): raised dark surface; bar-chart tracks and the skeleton band.
- **Housing** (#12110e) with **Housing Rule** (#302c25) and **Housing Muted** (#a9a193): the meter strip and the stub-page panels, identical in both themes.
- **Paper Text** (#ede6d8): dark-theme text, housing text, and the dark-theme ticket stock.
- **Muted** (#b3ab9d dark, #4b443a light) for reading paragraphs; **Faint** (#8f887b dark, #5f574b light) for labels and footnotes.
- **Rules** (#2a2722 / #3d382f dark, #d2c7b3 / #b8ab94 light): hairlines between sections, chart rows and nav; the strong rule outlines pills and icon buttons.
- **Paper Ground** (#efe8da), **Paper Surface** (#e6ddcc), **Ink** (#17140f): the light theme. The light ticket is brighter stock (#fbf8f1); ticket secondary text is #4f483d in both themes.

### Verdict tones
- **Verdict Green** (#2c7a47) "Worth it", **Verdict Yellow** (#8a5d00) "Close call", **Verdict Red** (#a3332a) "Not worth it". Used only on the fare ticket's mark and verdict word, always with the word and a plain sentence beside them.

### Named Rules
**The One Light Rule.** Amber is the only accent. If an element is amber, it must be active, actionable, or counting. A second accent hue is not allowed; verdict tones live on the ticket only.

**The Amber-Text Rule.** On the paper ground, amber as text uses #9a5a06, never #f2a93b. Amber fills (#f2a93b) stay the same in both themes and always carry #17130c text.

**The Housing Stays Black Rule.** The meter housing and stub panels keep #12110e in both themes. Theme changes repaint the ground, never the instrument.

## Typography
**Display Font:** Big Shoulders Display Variable (fallback Arial Narrow, sans-serif), weight 800, always uppercase. Tall, condensed, signage-like caps that read as the lettering on a meter or cab door.
**Numbers and Labels Font:** Martian Mono Variable (fallback ui-monospace), tabular figures. Every measured value, every label, every caption about data.
**Body Font:** Schibsted Grotesk Variable (fallback system-ui). Plain reading text: questions, verdict sentences, explanations.
All three are self-hosted through Fontsource.

### Hierarchy
- **Display** (800, clamp(56px, 9.2vw, 96px), line-height 0.88, -0.015em, max 20ch, balanced): the hero headline only. Stub pages use the same face at clamp(56px, 8vw, 112px).
- **Headline** (800, clamp(40px, 5.4vw, 72px), line-height 0.92, max 20ch): section titles.
- **Verdict** (800, 40px, line-height 0.95): the verdict word printed on the fare ticket.
- **Title** (800, 28px, line-height 1): route-stop titles; chart level names use 34px (26px on phones).
- **Readout** (Martian Mono 500, clamp(30px, 3.6vw, 54px), line-height 1, -0.03em): meter drum readouts.
- **Body** (16px, line-height 1.5; lead paragraphs 18px / 1.55; measure 46 to 62ch): reading text in Muted.
- **Label** (Martian Mono 11px, 0.12em tracking, uppercase, Faint): field labels inside the meter, chart column heads, tick captions. Data captions and deltas use Martian Mono 11 to 12px in sentence case.

### Named Rules
**The Measured-in-Mono Rule.** A number that came from a logged run is set in Martian Mono with tabular figures. Display caps never carry a measured value.

## Layout
Content sits in one container: max-width 1520px, inline padding clamp(20px, 4.4vw, 64px). Everything is left-aligned. Sections are separated by a 1px rule and padded clamp(72px, 9vw, 128px) top and bottom.

The hero is a named-area grid (`minmax(0, 1fr)` plus a 300 to 420px ticket column, 48px gap): headline, full-width meter strip, then the primary action and the reading note on the left with the ticket hanging off the strip on the right. The meter strip is a five-cell grid (tariff, three readouts, question) with hairline dividers and a full-width tick rule beneath.

Breakpoints, observed: 1100px (meter reflows to three columns, question cell moves first), 860px (hero stacks to one column: headline, action, meter, ticket, note; route turns vertical), 760px (nav links collapse into the origin menu; chart rows go to two columns), 640px (meter goes to two columns, tick rule halves to 50 wider ticks, tighter cells).

Spacing rhythm in use: 12px inside stacks, 24px between grouped items, 48 to 56px before a major block, section padding as above.

## Elevation & Depth
Flat. Depth comes from tone (housing black on the ground, panel black for tracks) and from 1px rules, never from shadows on panels.

**Shadow Vocabulary**
- Ticket drop (`0 18px 40px -18px rgb(0 0 0 / 0.55)`): the fare ticket only. It is paper hanging out of the meter, so it is the one object that casts a shadow.

**The One Paper Rule.** Only the fare ticket lifts off the page. Cards, panels, chart rows and the meter housing stay flat.

## Shapes
Corners describe the material. The meter housing and stub panels have a machined radius (14px). Tariff controls are tight (8px frame, 6px pill). Hairline elements such as bars, ticks and legend chips are nearly square (1 to 2px). Everything you press that is not a tariff is fully round (999px): the primary button, the switch, the theme and menu buttons, the progress tag.

The ticket is paper. It has square top corners, 4px bottom corners, and a serrated tear edge along its top made of a repeated 10px radial pattern. A dashed rule in ticket-muted separates its fine print. Route stops are 14px circles on a 2px line, hollow except the last, which is filled amber.

## Components
### Primary button
Character: the meter's one go-lever. Fare Amber fill, Amber Ink label in display caps 20px with 0.02em tracking, 16px 28px padding, pill radius, an inline SVG down-arrow. It is magnetic: it leans toward the cursor and its label leans a little further. There is exactly one on the site ("See the results"). Focus shows the shared 2px amber ring, offset 3px.

### Tariff buttons (segmented control)
Character: physical tariff keys. A 1px housing-rule frame with 8px radius and 3px padding; options in Martian Mono 18px, Housing Muted, Housing Text on hover. The active option sits on an amber pill (6px radius) and its label turns Amber Ink. The pill glides: the leading edge moves first, the trailing edge follows 80ms later.

### Flag switch (reasoning)
Character: the meter's flag. Track 56 by 30px, pill radius, Housing Rule when off and amber when on (the amber layer fades in). The 22px knob is Paper Text when off and Amber Ink when on; it stretches while travelling 26px and lands round. A mono uppercase 12px label beside it states the current state in words.

### Meter readouts (odometer)
Character: drum digits. Readout type in Housing Text; each changed digit rolls in its own column. A mono delta line below gives the change against L0 without reasoning, with the delta in bold.

### Fare ticket (signature)
Character: the printed receipt. Paper stock (#ede6d8 dark, #fbf8f1 light), Ink text, 22px 24px 26px padding, serrated top edge, the one shadow. It holds a 28px circled SVG mark in the verdict tone (a drawn check for "Worth it", an exclamation for "Close call", a cross for "Not worth it", a dash for the baseline), the verdict word, one plain sentence, and mono fine print below a dashed rule. Each new verdict feeds out of the meter with a short drop.

### Navigation
Character: a quiet top rail. Brand in display caps 22px with "ROI" in accent text; links in body 14px, Muted, turning to Text on hover or when current; a 1px rule beneath. The 40px round icon buttons (theme toggle and mobile menu) have a strong-rule outline that turns Text on hover. The theme toggle spreads the new ground out from the button. Below 760px a full-screen menu grows from the tapped button and lists the routes in display caps 44px over hairline rules.

### Results chart
Character: a printed tally. Rows over hairline rules: level name in display caps, paired 14px bars on Panel Black tracks (Text for reasoning off, amber for reasoning on), mono percentages and est. $ with "n =" beneath each. The chart is revealed by its own skeleton band sweeping across, not swapped in. A mono pill "Grid in progress, n = X of Y runs" states the sample size.

### Question wall
Character: a lamp board. One nearly square tile (3px radius) per bank question, grouped by difficulty; every tile is the same size. Lit amber means right, a hollow strong-rule outline means wrong, so amber still means "counting". Hover and focus use a Text outline and name the question below the wall. 20 columns on wide screens, 10 on phones.

### Budget inputs and table
The housing panel holds a mono volume field, a log-scale slider (amber fill, Paper knob) and the tariff and flag controls. The table reuses the results bars: Text for every setup, amber only for the one you run today. "Best value" is an outlined tag, not amber, because it is not the active row.

### Cost vs accuracy plot
Character: a survey chart, not a dashboard widget. It sits flat on the page with hairline gridlines. Amber (accent text color) marks only the setups no other setup beats: filled dots, one 2px line and bold labels. The rest are hollow Faint dots with Faint labels, never low opacity, so they stay readable. Thin vertical lines show the 95% ranges. Every dot has a direct label; labels never touch another label, a dot or the line, at any width. A plain sentence and a table say the same thing in words.

### Typed question panel
The housing panel holds the question field, a character count and Copy link, then the two readouts (Tokens, Est. $ per 100) and the tick rule. `--` means no price. Both kinds of quote share one table and ticket; a label on the page and above the question says which kind it is: "Logged: price and real result" or "Typed: price only". The off-topic message replaces the quote in plain sentence-case text, not display caps or red: it is a guess, not an error. "Price it anyway" sits right under it.

### SQL comparison
Changed lines carry a sign and weight: amber "+" on a faint amber tint for added, muted "-" for removed. No green or red.

### Stub panel and empty state
The stub routes reuse the Display headline, an 19px Muted lede, and a housing-black panel (14px radius, 28px padding) listing what is planned. Missing data shows a dashed strong-rule box with the exact command to run in mono.

## Do's and Don'ts
### Do:
- **Do** set every measured number in Martian Mono with tabular figures, and label dollar figures as "est. $".
- **Do** show the sample size ("n = ...") wherever an accuracy or average appears.
- **Do** keep Fare Amber (#f2a93b) for the active, actionable or counting element only, with Amber Ink (#17130c) on it.
- **Do** use #9a5a06 for amber text on the light paper ground.
- **Do** keep the meter housing #12110e in both themes.
- **Do** separate regions with 1px rules and tone, and keep content left-aligned in the 1520px container.
- **Do** draw icons as inline SVG strokes in currentColor.
- **Do** follow `docs/ui-motion.md` for motion: one effect per component in `frontend/src/effects/`, transform and opacity only (SVG exceptions listed there), 200 to 500ms, the shared easing cubic-bezier(0.2, 0.7, 0.2, 1) and the one shared spring for value changes, a reduced-motion final state, nothing looping.

### Don't:
- **Don't** add a second accent hue, or use green, yellow or red outside the fare ticket's verdict.
- **Don't** put shadows on the meter, panels or chart; the ticket drop (0 18px 40px -18px rgb(0 0 0 / 0.55)) is the only shadow.
- **Don't** use purple or blue gradient backgrounds, glassmorphism or blurred cards, emoji icons, centered hero stacks, or hype copy.
- **Don't** add small uppercase kicker lines above headings; mono labels name data fields, they do not introduce sections.
- **Don't** reuse the magnetic effect on a second button.
- **Don't** set measured values in the display face, or body copy in mono.
- **Don't** add 3D, looping ambient motion, or another animation library.
