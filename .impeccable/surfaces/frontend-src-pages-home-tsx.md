---
version: 1
slug: "frontend-src-pages-home-tsx"
primary_target: "frontend/src/pages/Home.tsx"
related_targets: ["frontend/src/App.tsx"]
---

# Surface brief: landing page (/)

Scope: landing page plus stub routes /ask, /results, /analysis, /settings in the same world.
Mode: Persuade. Audience: data team leads and portfolio visitors equally.
Job: understand in seconds that the tool quotes a question's cost and chance of being right before it runs, and see measured numbers.
Primary action: "See the results" (magnetic button) scrolls to Early results.
Proof: frontend/public/data/summary.json from scripts/export_dashboard.py (logged grid runs; n shown everywhere; est. $ labeled).
Constraints: dark default with light theme; one accent; Motion only; transform/opacity 150-400 ms, one easing, reduced-motion final states; no loops; no 3D, gradients, glass, emoji.

## Direction contract

THESIS: Every data question gets a fare quote before the ride. The page is a working fare meter, refusing the dark-SaaS hero with a screenshot and a row of feature cards.

OWN-WORLD: Matte meter-housing black (#0e0d0b) and a slightly raised panel (#151411), warm paper off-white text (#ede6d8), one amber accent (#f2a93b) for the active tariff, primary action and particles. Big Shoulders Display condensed caps for headlines, Martian Mono for every measured number and label, Schibsted Grotesk for reading text. Components are meter parts: tariff buttons (segmented control), a flag switch (reasoning), drum-digit readouts (odometer), a thermal fare ticket (verdict) on paper stock. Light theme: the ticket's paper becomes the ground, housing becomes ink.

STORY: The visitor reads the headline, flips tariffs L0-L3 and reasoning, watches tokens, est. $ and chance right roll, reads the printed verdict sentence, then follows "See the results" to measured accuracy by level with n and the 800-run grid progress.

FIRST VIEWPORT: Nav rule across the top. Huge condensed headline over two lines, left-aligned at about 8vw. Below it one full-width meter strip: tariff + flag cell, three drum readouts, question cell. The fare ticket hangs off the strip's lower right and runs past the fold. Magnetic primary button and one-line subcopy bottom-left under the strip. Particles shed from the cursor inside the hero only.

FORM: Fare Meter, position 5 of 7 grounded candidates, seed:9ca1be3364c5accd. Raises: readouts show change versus the L0 baseline; a live mono line names the quoted setup; page staged quote, ticket, method, results; token ticks repeat in whole units as the meter rule; running a query framed as the threshold the quote protects; one meter rule line organizes the layout.

FINISH: "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"

## Open decisions
- summary.json is gitignored; a public deploy needs the owner's decision to commit it.
