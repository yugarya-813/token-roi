# Token ROI Tracker: what extra tokens buy

One-page summary. Every number here comes from logged runs; the full tables are in
[results.md](results.md). All data is generated fake data. Dollar figures are **estimates**:
tokens x the public paid price per token. Every run used free tiers; nothing was billed.

## The question

An AI agent that answers questions over a data warehouse can be given more context (column
descriptions, business rules, worked examples) and can be asked to reason first. Both cost tokens.
Is the extra spend worth it, and can you tell before the question runs?

## The setup

- **Warehouse.** Fake insurance data: members, policies, claims, payments and service calls,
  about 0.9 GB, in DuckDB and the BigQuery sandbox. Ten traps are planted on purpose: duplicate
  claims, test accounts, paid vs. unpaid payouts and more.
- **Questions.** 100 bank questions (30 easy, 40 medium, 20 hard, 10 vague), each with a stored
  right answer from hand-written SQL. Another 20 questions were written after training, as an
  unseen test.
- **Setups.** Four context levels (L0 names only, L1 + descriptions, L2 + business rules,
  L3 + worked examples), each with reasoning off and on: 8 setups.
- **Grid.** Every question at every setup, once, with `gemini-3.5-flash-lite`: 800 bank runs and
  160 unseen runs. Grading compares numbers to the stored answer (counts exact, sums and averages
  within 0.1%). No AI judge.

## What was measured

1. **Context ladder.** L0 without reasoning got 19% right. L2 without reasoning got 97% (95% range
   92-99%) for est. $0.13 per 100 questions. Going from L1 to L2 fixed 61 questions and broke 0
   (McNemar p = 8.7e-19). Business rules are the step that matters.
2. **Reasoning.** It costs 3.8x to 17.1x more per question. It helped where context is thin
   (L1: 36% to 81%). At L2 and L3 the change is within noise.
3. **At scale.** For 100,000 questions a month, always L3 with reasoning would cost about
   est. $527.55 for ~94,000 right answers. L2 without reasoning would cost about est. $129.38 for
   ~97,000.
4. **Pre-flight quote.** Before a question runs, a small model predicts tokens, est. $ and chance
   right for each setup. It uses the question text, exact prompt token counts, and one cheap draft
   SQL with a free BigQuery dry run. On the 20 unseen questions its chance-right predictions scored
   Brier 0.098, against 0.113 for per-setup averages (lower is better). The median error was 20%
   for output tokens and 11% for est. $.
5. **Router.** Routing each question to the setup with the best expected value (chance right
   times a $1.00 value per right answer, minus the estimated cost), with the 1 GB scan limit on, got 96/100 right for est. $0.36 per 100 questions,
   including the pre-flight call. Always L3 with reasoning got 94/100 for est. $0.53. Always L2
   without reasoning got 97/100 for est. $0.13. **A per-question router does not pay off here:**
   one well-chosen fixed setup wins.
6. **Scan limit.** The largest logged query scans 371 MB, so the 1 GB limit never blocks for size.
   Before the fix, 62 of 960 logged runs had SQL whose dry run failed, so their scan could not be
   checked and they ran anyway. A fixed DuckDB-to-BigQuery translation now checks 61 of them. The
   last one is blocked by default, which costs one right answer.
7. **Safety.** The agent may only run one read-only `SELECT`. The engines are read-only, every
   BigQuery query has a byte cap, and a local DuckDB query is stopped after 30 s. In 12 live
   prompt-injection attempts the model declined 8, answered 4 with a safe `SELECT`, and wrote
   forbidden SQL once, which the guard rejected. Forbidden SQL run: 0. API key in any output: no.
   Offline, the guard rejects 65 attack queries in both SQL dialects and passes all 108 gold queries.

## What it means

- Give the model the business rules. That is where the right answers come from.
- Turn reasoning on only when context is thin; once the rules are in the prompt it mostly adds cost.
- Measure before you route. Here a per-question router lost to the best fixed setup, because one
  setup was both cheap and nearly always right.
- The worth-it verdict prices the *extra* right answers a richer setup buys, not the total bill.
  That is the number a person can act on.

## Limits

- One synthetic warehouse and one model; real schemas are messier and other models may rank the
  setups differently.
- 100 bank questions, one run per setup, so the 95% ranges for the top setups overlap and
  run-to-run variation is not measured.
- Prices are estimates, not a bill. The runs read local DuckDB, so no scan cost is included.
- 12 live attacks with one model show that the safety layers held against those attacks, not that
  no attack exists.

## Reproduce

See the [README](../README.md#quickstart). Rebuild the data with
`python data/generate.py && python warehouse/load.py`, run the grid with
`python scripts/run_grid.py --resume`, and write the results with `python scripts/analyze.py`.
The site is static: `python scripts/export_dashboard.py` writes its data, and the Ask page replays
logged questions. To quote and run a new question, use `python -m router.run "your question" --run`.
