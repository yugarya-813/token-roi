# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
- **Data team leads** deciding how much context and reasoning to give an AI agent that answers
  data-analysis questions over a warehouse. Their job: keep answers right without paying for
  tokens and scans that don't help.
- **Portfolio visitors** (engineers and reviewers reading the public repo). Their job: understand
  the idea in seconds and see that the numbers are measured, not claimed.
Both audiences matter equally.

## Product Purpose
Token ROI Tracker predicts, before an AI agent runs a data question, what each setup will cost
(tokens, data scanned, estimated dollars) and how likely it is to be right, then gives a
worth-it verdict in one plain sentence. Success: a person picks the cheapest setup that is good
enough, and huge scans are blocked before they run.

## Positioning
The verdict is computed from logged runs of a real agent on a real (fake-data) warehouse: every
question answered at four context levels, with reasoning off and on, each graded against a stored
correct answer. It prices the *extra* right answers a richer setup buys, not just the total bill.

## Operating Context
Analysts ask business questions ("total payout on auto claims for Texas members in Q3 2026");
the agent writes SQL against BigQuery or DuckDB. Context levels: L0 table and column names,
L1 + descriptions and sample values, L2 + business definitions, L3 + worked examples.
Verdict rule: green "Worth it" when cost per extra right answer < 0.8 x the value of a right
answer (default $1.00), yellow "Close call" within 20%, red "Not worth it" otherwise or when
accuracy doesn't improve.

## Capabilities and Constraints
- Built today: fake warehouse, 100-question bank with checked answers, agent with read-only SQL
  guard, cost meter, resumable grid (800 runs, in progress).
- Not built yet: Ask, Results, Analysis, Settings screens, pre-flight model, router, API.
  These routes exist as stubs.
- Zero cost: free tiers only. Dollar figures are estimates (tokens x public paid price) and must
  be labeled as estimates everywhere.
- Every number shown must come from a logged run. All member data is generated fake data.

## Brand Commitments
- Name: Token ROI Tracker. Voice: plain, specific, numerate; no hype.
- Binding visual constraints from the owner: dark mode by default; restrained palette with one
  accent; distinctive type pairing; no purple/blue gradient backgrounds, no glassmorphism cards,
  no emoji icons, not everything centered, no 3D, no generic AI copy.
- Motion: Motion (formerly Framer Motion) is the only animation library; transform and opacity
  only, 150-400 ms, one shared easing, reduced-motion fallbacks, nothing loops.

## Evidence on Hand
- `logs/runs.duckdb` (grid runs; exported to `frontend/public/data/summary.json` by
  `scripts/export_dashboard.py`). Sample question for the hero: Q008.
- No testimonials, customers, pricing, or deployments exist; do not invent any.

## Product Principles
1. Measured, not claimed: show n and the source next to every number.
2. One plain sentence beats a dashboard for the decision.
3. Estimates are labeled as estimates.
4. Cheapest setup that is good enough wins.

## Accessibility & Inclusion
Respect prefers-reduced-motion everywhere; keyboard-operable controls; WCAG AA contrast in both themes.
