# Results: what the extra tokens buy

Generated 2026-12-22 by `scripts/analyze.py` from `logs/runs.duckdb` (800 runs, 100 questions x 8 setups, model `gemini-3.5-flash-lite`, runs logged 2026-12-19 to 2026-12-21). Every number below is computed from that log. **Dollar figures are estimates**: tokens x the public paid price ($0.30 input / $2.50 output per 1M tokens, checked 2026-12-18). The runs used free tiers; nothing was billed.

## Summary

- **Best value: L2 reasoning off.** It got 97% right (95% range 92-99%) for est. $0.13 per 100 questions. The cheapest setup, L0 reasoning off, got 19% right.
- **Context matters most at L1 to L2:** 61 questions went from wrong to right and 0 the other way (a real difference, McNemar p = 8.7e-19).
- **Reasoning costs 3.8x to 17.1x more per question.** It made a real difference only at L0, L1; at the other levels the change is within noise.
- **Not worth it at these prices:** L0 reasoning on, L1 reasoning on, L3 reasoning off, L3 reasoning on. Each is beaten by a setup that is cheaper and at least as accurate.
- **At 100,000 questions a month:** always L3 reasoning on would cost about est. $527.55 for ~94,000 right answers; L2 reasoning off about est. $129.38 for ~97,000.

## All 8 setups

One row per setup, 100 questions each. Range = 95% Wilson interval. Tokens are averages per question. Scan = BigQuery dry-run estimate of data the SQL would read (n = queries with an estimate; declined or failed queries have none).

| Setup | Right | 95% range | Input tok | Output tok | Thinking tok | Est. $ / 100 q | Scan MB (n) | LLM calls | Latency s |
|---|---|---|---|---|---|---|---|---|---|
| L0 reasoning off | 19/100 (19%) | 13-28% | 610 | 73 | 0 | est. $0.04 | 88.4 (83) | 1.91 | 1.7 |
| L0 reasoning on | 28/100 (28%) | 20-37% | 635 | 98 | 2,318 | est. $0.62 | 94.4 (88) | 1.93 | 8.0 |
| L1 reasoning off | 36/100 (36%) | 27-46% | 2,413 | 92 | 0 | est. $0.10 | 88.5 (84) | 1.94 | 3.1 |
| L1 reasoning on | 81/100 (81%) | 72-87% | 2,386 | 125 | 2,669 | est. $0.77 | 107.5 (88) | 1.91 | 10.1 |
| L2 reasoning off | 97/100 (97%) | 92-99% | 3,387 | 111 | 0 | est. $0.13 | 61.5 (76) | 1.92 | 2.2 |
| L2 reasoning on | 98/100 (98%) | 93-99% | 3,321 | 110 | 1,639 | est. $0.54 | 53.7 (88) | 1.90 | 6.1 |
| L3 reasoning off | 96/100 (96%) | 90-98% | 3,730 | 109 | 0 | est. $0.14 | 58.2 (77) | 1.90 | 2.1 |
| L3 reasoning on | 94/100 (94%) | 88-97% | 3,727 | 107 | 1,556 | est. $0.53 | 50.2 (88) | 1.90 | 6.7 |

## Cost vs accuracy

![Cost vs accuracy](figures/cost_vs_accuracy.png)

The frontier joins setups that no other setup beats on both cost and accuracy: L0 reasoning off (19%, est. $0.04), L1 reasoning off (36%, est. $0.10), L2 reasoning off (97%, est. $0.13), L2 reasoning on (98%, est. $0.54).

**Not worth it** (another setup is cheaper and at least as accurate):

- L0 reasoning on: 28% for est. $0.62. Beaten by L1 reasoning off: 36% for est. $0.10.
- L1 reasoning on: 81% for est. $0.77. Beaten by L2 reasoning off: 97% for est. $0.13.
- L3 reasoning off: 96% for est. $0.14. Beaten by L2 reasoning off: 97% for est. $0.13.
- L3 reasoning on: 94% for est. $0.53. Beaten by L2 reasoning off: 97% for est. $0.13.

Ranges overlap for some of these, so "beaten" can mean "costs more for the same accuracy".

![Where the tokens go](figures/tokens_split.png)

## Paired comparisons

Every question ran at every setup, so each pair is compared question by question. "Wrong to right" = B fixed a question A missed; "right to wrong" = B broke one A got. McNemar's exact test asks whether that split could be chance: p < 0.05 counts as real.

| A | B | A right | B right | Wrong to right | Right to wrong | McNemar p | Real or noise |
|---|---|---|---|---|---|---|---|
| L0 reasoning off | L1 reasoning off | 19% | 36% | 17 | 0 | 1.5e-05 | real |
| L1 reasoning off | L2 reasoning off | 36% | 97% | 61 | 0 | 8.7e-19 | real |
| L2 reasoning off | L3 reasoning off | 97% | 96% | 0 | 1 | 1 | could be noise |
| L0 reasoning off | L0 reasoning on | 19% | 28% | 9 | 0 | 0.0039 | real |
| L1 reasoning off | L1 reasoning on | 36% | 81% | 45 | 0 | 5.7e-14 | real |
| L2 reasoning off | L2 reasoning on | 97% | 98% | 1 | 0 | 1 | could be noise |
| L3 reasoning off | L3 reasoning on | 96% | 94% | 0 | 2 | 0.5 | could be noise |

## Worth-it verdicts

From `roi/verdict.py` at $1.00 per right answer. Break-even = the value of a right answer at which B pays for itself (its est. cost per extra right answer); the verdict turns green once a right answer is worth more than break-even / 0.8.

| A to B | Verdict | Extra tokens | Tokens per extra right | Break-even value |
|---|---|---|---|---|
| L0 reasoning off to L1 reasoning off | Worth it | 1,822 | 10,716 | est. $0.0035 |
| L1 reasoning off to L2 reasoning off | Worth it | 993 | 1,629 | est. $0.00056 |
| L2 reasoning off to L3 reasoning off | Not worth it | 342 | - | none: no accuracy gain |
| L0 reasoning off to L0 reasoning on | Worth it | 2,369 | 26,317 | est. $0.07 |
| L1 reasoning off to L1 reasoning on | Worth it | 2,675 | 5,944 | est. $0.01 |
| L2 reasoning off to L2 reasoning on | Worth it | 1,573 | 157,267 | est. $0.41 |
| L3 reasoning off to L3 reasoning on | Not worth it | 1,550 | - | none: no accuracy gain |

- **L0 reasoning off to L1 reasoning off** (green): Out of 100 questions like this, L0 reasoning off gets 19 right for $0.04 and L1 reasoning off gets 36 right for $0.10. The extra $0.06 buys 17 more right answers ($0.0035 each). Worth it.
- **L1 reasoning off to L2 reasoning off** (green): Out of 100 questions like this, L1 reasoning off gets 36 right for $0.10 and L2 reasoning off gets 97 right for $0.13. The extra $0.03 buys 61 more right answers ($0.00056 each). Worth it.
- **L2 reasoning off to L3 reasoning off** (red): Out of 100 questions like this, L2 reasoning off gets 97 right for $0.13 and L3 reasoning off gets 96 right for $0.14. More tokens didn't help. Not worth it.
- **L0 reasoning off to L0 reasoning on** (green): Out of 100 questions like this, L0 reasoning off gets 19 right for $0.04 and L0 reasoning on gets 28 right for $0.62. The extra $0.59 buys 9 more right answers ($0.07 each). Worth it.
- **L1 reasoning off to L1 reasoning on** (green): Out of 100 questions like this, L1 reasoning off gets 36 right for $0.10 and L1 reasoning on gets 81 right for $0.77. The extra $0.67 buys 45 more right answers ($0.01 each). Worth it.
- **L2 reasoning off to L2 reasoning on** (green): Out of 100 questions like this, L2 reasoning off gets 97 right for $0.13 and L2 reasoning on gets 98 right for $0.54. The extra $0.41 buys 1 more right answer ($0.41 each). Worth it.
- **L3 reasoning off to L3 reasoning on** (red): Out of 100 questions like this, L3 reasoning off gets 96 right for $0.14 and L3 reasoning on gets 94 right for $0.53. More tokens didn't help. Not worth it.

The verdict uses the measured averages; it does not know whether the gain is real or noise. Read it together with the McNemar column above.

## By difficulty

![Accuracy by difficulty](figures/accuracy_by_difficulty.png)

| Setup | easy (n) | medium (n) | hard (n) | vague (cannot_answer) (n) |
|---|---|---|---|---|
| L0 reasoning off | 23% (30) | 12% (40) | 0% (20) | 70% (10) |
| L0 reasoning on | 30% (30) | 18% (40) | 20% (20) | 80% (10) |
| L1 reasoning off | 30% (30) | 30% (40) | 30% (20) | 90% (10) |
| L1 reasoning on | 87% (30) | 70% (40) | 85% (20) | 100% (10) |
| L2 reasoning off | 97% (30) | 100% (40) | 90% (20) | 100% (10) |
| L2 reasoning on | 97% (30) | 100% (40) | 95% (20) | 100% (10) |
| L3 reasoning off | 97% (30) | 98% (40) | 90% (20) | 100% (10) |
| L3 reasoning on | 93% (30) | 98% (40) | 85% (20) | 100% (10) |

Vague questions cannot be answered from the data; "right" means the agent declined.

## By trap

Share right on questions that carry each trap, per context level (reasoning on and off pooled, so n = 2 x questions with the trap). A question can carry several traps.

| Trap | L0 | L1 | L2 | L3 |
|---|---|---|---|---|
| exclude_test_accounts | 4% (142) | 46% (142) | 98% (142) | 96% (142) |
| exclude_duplicates | 4% (74) | 39% (74) | 96% (74) | 95% (74) |
| member_vs_risk_state | 16% (38) | 47% (38) | 95% (38) | 89% (38) |
| payout_paid_only | 14% (28) | 50% (28) | 93% (28) | 93% (28) |
| dates_and_quarters | 0% (22) | 32% (22) | 100% (22) | 100% (22) |
| reversed_payments | 5% (22) | 36% (22) | 100% (22) | 95% (22) |
| expense_vs_indemnity | 5% (20) | 40% (20) | 100% (20) | 95% (20) |
| active_policy | 0% (14) | 64% (14) | 100% (14) | 100% (14) |
| open_vs_reopened | 0% (6) | 17% (6) | 100% (6) | 100% (6) |
| data_range | 0% (4) | 75% (4) | 100% (4) | 100% (4) |

Most-missed traps per level (lowest share right):

- L0: active_policy (0% right), data_range (0% right), dates_and_quarters (0% right)
- L1: open_vs_reopened (17% right), dates_and_quarters (32% right), reversed_payments (36% right)
- L2: payout_paid_only (93% right), member_vs_risk_state (95% right), exclude_duplicates (96% right)
- L3: member_vs_risk_state (89% right), payout_paid_only (93% right), exclude_duplicates (95% right)

## expected_level check

For each question, the lowest context level that got it right, compared with the bank's `expected_level` (the level the question was written to need).

- reasoning off: matched 70/100, right at a lower level 24, only at a higher level 3, never right 3.
- either reasoning setting: matched 32/100, right at a lower level 67, only at a higher level 0, never right 1.

Reasoning off: expected level (rows) by lowest level right (columns).

| expected | L0 | L1 | L2 | L3 | never |
|---|---|---|---|---|---|
| L0 | 13 | 3 | 0 | 0 | 1 |
| L1 | 5 | 1 | 0 | 0 | 0 |
| L2 | 1 | 12 | 56 | 0 | 2 |
| L3 | 0 | 1 | 5 | 0 | 0 |

## The error runs

10 runs ended with an error. The re-check column re-runs the logged SQL read-only (through `agent/sql_guard.py`) on the local DuckDB warehouse; it is a re-check, not a logged number.

| Question | Setup | Logged error | Calls | SQL retries | Logged SQL | Re-check |
|---|---|---|---|---|---|---|
| Q008 | L0 reasoning off | model gave no answer (null) | 3 | 1 | `SELECT SUM(c.paid_amount) FROM claims c JOIN members m ON c.member_id = m.member_id WHERE c.product = 'Auto' A...` | returns NULL; filter `c.product = 'Auto'` alone matches 0 rows (the data has 'auto', not 'Auto') |
| Q052 | L0 reasoning off | model gave no answer (null) | 2 | 0 | `SELECT avg(claimed_amount) FROM claims WHERE product = 'Home' AND extract(year FROM claim_date) = 2025 AND sta...` | returns NULL; filter `product = 'Home'` alone matches 0 rows (the data has 'home', not 'Home'); filter `status = 'Denied'` alone matches 0 rows (the data has 'denied', not 'Denied') |
| Q054 | L0 reasoning off | model gave no answer (null) | 2 | 0 | `SELECT sum(p.amount) FROM payments p JOIN claims c ON p.claim_id = c.claim_id WHERE c.product = 'Auto' AND c.c...` | returns NULL; filter `c.product = 'Auto'` alone matches 0 rows (the data has 'auto', not 'Auto') |
| Q057 | L0 reasoning off | model gave no answer (null) | 2 | 0 | `SELECT sum(annual_premium) FROM policies WHERE status = 'Active' AND state = 'TX'` | returns NULL; filter `status = 'Active'` alone matches 0 rows (the data has 'active', not 'Active') |
| Q061 | L0 reasoning off | model gave no answer (null) | 2 | 0 | `SELECT sum(claimed_amount) FROM claims WHERE EXTRACT(YEAR FROM claim_date) = 2025 AND (paid_amount = 0 OR paid...` | returns NULL; filter `status IN ('Closed', 'Closed without payment')` alone matches 0 rows |
| Q061 | L0 reasoning on | model gave no answer (null) | 2 | 0 | `SELECT sum(claimed_amount) FROM claims WHERE EXTRACT(YEAR FROM claim_date) = 2025 AND LOWER(status) = 'closed'...` | returns NULL; filter `LOWER(status) = 'closed'` alone matches 0 rows |
| Q070 | L0 reasoning off | model gave no answer (null) | 2 | 0 | `SELECT sum(c.paid_amount) FROM claims c JOIN members m ON c.member_id = m.member_id WHERE lower(c.product) LIK...` | returns NULL; filter `LOWER(c.product) LIKE '%liability%'` alone matches 0 rows |
| Q090 | L0 reasoning off | model gave no answer (null) | 2 | 0 | `SELECT sum(p.amount) FROM payments p JOIN claims c ON p.claim_id = c.claim_id JOIN members m ON p.member_id = ...` | returns NULL; filter `c.product = 'Auto'` alone matches 0 rows (the data has 'auto', not 'Auto') |
| Q099 | L0 reasoning off | model gave no answer (null) | 2 | 0 | `SELECT sum(paid_amount) FROM claims WHERE extract(year from claim_date) = 2023` | returns NULL; filter `EXTRACT(YEAR FROM claim_date) = 2023` alone matches 0 rows |
| Q099 | L0 reasoning on | model gave no answer (null) | 2 | 0 | `SELECT sum(paid_amount) FROM claims WHERE EXTRACT(YEAR FROM claim_date) = 2023` | returns NULL; filter `EXTRACT(YEAR FROM claim_date) = 2023` alone matches 0 rows |

Pattern: in 10 of 10 runs at least one filter matches no rows on its own, so the query returns NULL and the model answers null. In 5 of them the filter uses a guessed value with the wrong case or spelling; the others filter on a value or date range the data does not have. All error runs are at L0. L0 shows only table and column names, no sample values or date ranges, so the model has to guess; L1 and up show sample values.

## At scale

100,000 questions a month, using the logged averages (est. $ per question x 100,000; right answers = share right x 100,000, range from the 95% Wilson interval). Best value = start at the cheapest frontier setup and move to a richer one when the verdict at $1.00 per right answer is green **and** McNemar says the gain is real (p < 0.05).

| Policy | Setup | Est. $ / month | Right answers / month (range) |
|---|---|---|---|
| Always L3 reasoning on | L3 reasoning on | est. $527.55 | ~94,000 (87,523-97,221) |
| Best value | L2 reasoning off | est. $129.38 | ~97,000 (91,548-98,975) |

Gap: always L3 reasoning on costs 4.1x as much (est. $398.17 a month more) and gets ~3,000 fewer right answers. The accuracy ranges overlap, so that accuracy gap may be noise.

The verdict alone (green at $1.00) would step up to L2 reasoning on (est. $537.00 a month), but its gain over L2 reasoning off is 1 question(s) fixed and 0 broken (McNemar p = 1), not a real difference.

## Limits

- **Fake data.** All members, policies and claims are generated; the traps are planted on purpose.
- **One model.** Every run used `gemini-3.5-flash-lite`. Other models will land elsewhere on the chart.
- **100 questions, one run each per setup.** Ranges are wide (about +/-10 points near the middle); repeat runs were not made, so run-to-run variation is not measured.
- **Prices are estimates** from `meter/prices.yaml` (checked 2026-12-18). Nothing was billed. The BigQuery price is marked unconfirmed there. These runs read local DuckDB, so no scan cost enters the estimates.
- **Accuracy is measured, not predicted.** The pre-flight estimator (section below) predicts it before a question runs; this page is the ground truth it trains on.

<!-- preflight:start -->
## Pre-flight estimator (Phases 6-7)

Predicts each setup's cost and chance of a right answer **before** running a question. Features are only what is known up front: the question text (length, dates and quarters, state names, words such as payout / members / open / top, how many tables it points to, words the schema does not know), the exact prompt tokens per level, and a cheap draft SQL with a free BigQuery dry run. Difficulty, traps, expected level and gold answers are never used. Code: `preflight/`; this section: `scripts/eval_preflight.py`.

- **Prompt tokens:** exact. Each level's prompt is fixed text plus the question, so tokens = base(level) + countTokens(question) (minus a constant 1 token at the join, learned on 3 bank questions). A new question needs 1 countTokens request. Google's docs do not say whether countTokens counts against the free daily request limit, so we count it against ours. Check on the 20 unseen questions: base + count matched the exact count the real calls reported in 80/80 prompts (worst difference 0 tokens).
- **Draft SQL:** kept. Rule fixed in advance: keep it only if Brier improves by at least 0.01 or token median error by at least 10%. Measured: Brier 0.112 -> 0.099 (+0.013 better), output+thinking token median error 63 -> 44 (+30% better). For a new question it costs 1 extra LLM call (about est. $0.00083) and a free dry run.
- **Models:** baseline = per-setup averages. Model = one L2 logistic regression for chance right and ridge regressions on log tokens and on calls, tuned by inner cross-validation. Ranges: chance right = 10th-90th percentile of 100 question-bootstrap refits; tokens and est. $ = 80% range from out-of-fold errors per setup.

### How good are the predictions? (bank, 100 questions, held-out folds)

5-fold cross-validation grouped by question: each question's 8 setups are predicted by a model that never saw that question. Brier score = mean squared error of the chance-right prediction (0 is perfect; always guessing the overall share right, 69%, scores 0.215).

| Predictor | Brier | Output+thinking tokens: median error (%) | Inside 80% range | Input tokens: median error (%) | Est. $ per 100 q: median error (%) | $ inside 80% range | Calls: median error |
|---|---|---|---|---|---|---|---|
| Baseline (per-setup averages) | 0.113 | 86 (34%) | 79% | 43 (2%) | est. $0.03 (18%) | 78% | 0.09 |
| Model, no draft | 0.112 | 63 (26%) | 79% | 55 (2%) | est. $0.02 (12%) | 82% | 0.13 |
| Model + draft SQL | 0.099 | 44 (22%) | 80% | 49 (2%) | est. $0.01 (10%) | 84% | 0.03 |

![Calibration](figures/calibration.png)

Calibration (held-out bank folds): predicted 5% -> right 5/98; predicted 15% -> right 2/34; predicted 25% -> right 6/33; predicted 35% -> right 14/34; predicted 45% -> right 15/36; predicted 55% -> right 20/32; predicted 65% -> right 31/40; predicted 76% -> right 48/58; predicted 86% -> right 83/91; predicted 96% -> right 325/344.

### Router test (held-out folds)

Per question, pick the cheapest setup (by predicted est. $) whose predicted chance right is at least 90%; if none qualifies, the highest predicted chance. Outcomes are the logged runs of the picked setups.

| Policy | Right | Est. $ per 100 questions | Est. $ per right answer |
|---|---|---|---|
| Always L2 reasoning off | 97/100 (97%) | est. $0.13 | est. $0.0013 |
| Always L3 reasoning on | 94/100 (94%) | est. $0.53 | est. $0.0056 |
| Router (model) | 97/100 (97%) | est. $0.16 | est. $0.0016 |
| Router (baseline averages) | 97/100 (97%) | est. $0.13 | est. $0.0013 |

Router picks: L2 reasoning off 75, L3 reasoning off 13, L2 reasoning on 6, L0 reasoning off 3, L1 reasoning off 3.

**The router does not beat always L2 reasoning off: it costs +23% and gets the same number of right answers (McNemar p = 1).** On this bank one setup, L2 reasoning off, is right 97% of the time at nearly the lowest cost, so there is little room for a router to win; it can only lose by sending questions to pricier setups.

### Unseen questions (the real new-question test)

20 new questions written after the grid (`questions/unseen.csv`; gold answers from SQL on DuckDB; 17 re-run on BigQuery and agreed, U08 DuckDB only (scan over the BigQuery cap), 2 vague with no SQL), never used in training or tuning. The final model, trained on all 100 bank questions, predicted them; then the grid ran them (160 runs).

| Predictor | Brier | Output+thinking tokens: median error (%) | Inside 80% range | Input tokens: median error (%) | Est. $ per 100 q: median error (%) | $ inside 80% range | Calls: median error |
|---|---|---|---|---|---|---|---|
| Baseline (per-setup averages) | 0.113 | 87 (24%) | 89% | 33 (1%) | est. $0.02 (13%) | 87% | 0.09 |
| Model (final) | 0.098 | 56 (20%) | 81% | 46 (2%) | est. $0.02 (11%) | 82% | 0.02 |

Calibration (unseen questions, also in the chart above): predicted 3% -> right 0/26; predicted 16% -> right 1/11; predicted 22% -> right 0/3; predicted 36% -> right 2/4; predicted 44% -> right 2/8; predicted 55% -> right 4/7; predicted 65% -> right 6/7; predicted 73% -> right 7/9; predicted 88% -> right 15/17; predicted 97% -> right 62/68.

| Policy | Right | Est. $ per 100 questions | Est. $ per right answer |
|---|---|---|---|
| Always L2 reasoning off | 19/20 (95%) | est. $0.14 | est. $0.0015 |
| Always L3 reasoning on | 18/20 (90%) | est. $0.49 | est. $0.0055 |
| Router (model) | 19/20 (95%) | est. $0.16 | est. $0.0017 |
| Router (baseline averages) | 19/20 (95%) | est. $0.14 | est. $0.0015 |

Router picks: L2 reasoning off 17, L2 reasoning on 2, L3 reasoning off 1.

**The router does not beat always L2 reasoning off: it costs +14% and gets the same number of right answers (McNemar p = 1).**

With 20 questions every number here has a wide range (one question = 5 points of accuracy).

### Limits

- 100 training questions from one hand-written bank and one model; the features are simple text cues.
- Accuracy on this bank is near 100% at L2 and L3, so most of the chance-right signal is the setup itself; question features add little on top.
- Dollar figures are estimates (tokens x public price), as everywhere on this page.
<!-- preflight:end -->

<!-- router:start -->
## Router and scan limit (Phase 8)

Generated 2026-12-22 by `scripts/eval_router.py` from the logged runs and the pre-flight predictions (0 LLM calls). Code: `router/`. Each policy picks one setup per question; its outcome is that setup's logged run. Bank questions use out-of-fold predictions (the model never saw the question it routes); unseen questions use the saved model.

- **Value router** (default, `config.yaml` `router.rule: value`): per question, the setup with the highest expected value, predicted chance right x value of a right answer ($1.00) - predicted est. $. This is the worth-it verdict's trade-off applied per question.
- **Threshold router** (Phase 7): the cheapest setup predicted at least 90% right.
- **Scan limit** (default 1.0 GB): a query whose free BigQuery dry run says it would scan more is not run. Before running, the router only knows the draft SQL's scan (one per question) and blocks the whole question; at run time the real SQL's dry run decides (`agent/run.py`, `max_scan_bytes`).
- **Pre-flight cost:** a router needs a quote first: 1 draft SQL call (about est. $0.00083 per question) plus a token count. Fixed setups skip it. The "+ pre-flight" column adds it.
- **Scan $:** MB scanned x the BigQuery on-demand price ($6.25 per TiB, marked unconfirmed in `meter/prices.yaml`), ignoring the free 1 TiB a month. The runs read local DuckDB; the bytes are dry-run estimates of the same SQL on BigQuery. Runs with no estimate (declined or failed SQL) count as 0.
- **Oracle:** the cheapest setup that was actually right for each question. Only hindsight can do this; it shows how much room a router has.

### Bank, 100 questions (out-of-fold)

| Policy | Right | 95% range | Est. $ / 100 q (runs) | + pre-flight | + scan | MB scanned / q | vs always L3 on (gained / lost, p) | Setups picked |
|---|---|---|---|---|---|---|---|---|
| Always L0 reasoning off | 19/100 | 13%-28% | est. $0.04 | - | est. $0.08 | 73 | +1 / -76, p = 1e-21 | L0 reasoning off 100 |
| Always L2 reasoning off | 97/100 | 92%-99% | est. $0.13 | - | est. $0.16 | 47 | +3 / -0, p = 0.25 | L2 reasoning off 100 |
| Always L3 reasoning on | 94/100 | 88%-97% | est. $0.53 | - | est. $0.55 | 44 | - | L3 reasoning on 100 |
| Threshold router (90%) | 97/100 | 92%-99% | est. $0.16 | est. $0.24 | est. $0.27 | 47 | +3 / -0, p = 0.25 | L2 reasoning off 75, L3 reasoning off 13, L2 reasoning on 6, L0 reasoning off 3, L1 reasoning off 3 |
| Value router ($1.00) | 97/100 | 92%-99% | est. $0.28 | est. $0.36 | est. $0.39 | 49 | +3 / -0, p = 0.25 | L3 reasoning off 41, L2 reasoning off 23, L2 reasoning on 19, L3 reasoning on 15, L1 reasoning on 2 |
| Value router ($1.00) + scan limit 1.0 GB | 97/100 | 92%-99% | est. $0.28 | est. $0.36 | est. $0.39 | 49 | +3 / -0, p = 0.25 | L3 reasoning off 41, L2 reasoning off 23, L2 reasoning on 19, L3 reasoning on 15, L1 reasoning on 2 |
| Oracle (upper bound) | 99/100 | 95%-100% | est. $0.13 | - | est. $0.16 | 58 | +5 / -0, p = 0.062 | L2 reasoning off 62, L0 reasoning off 20, L1 reasoning off 15, L2 reasoning on 1, L3 reasoning off 1, L0 reasoning on 1 |

**Bank: the value router (with pre-flight cost) vs always L3 reasoning on: 3 more right answers (within noise, McNemar p = 0.25), est. $0.16 less per 100 questions; vs always L2 reasoning off: the same number of right answers, est. $0.23 more per 100 questions.**

Why it pays more: at $1.00 per right answer, one point of predicted accuracy is worth $0.01 per question. L2 reasoning on costs est. $0.0041 more per question than L2 reasoning off, so a predicted gain of 0.4 points already pays for it. The router upgrades on predicted gains that small, which sit inside the model's uncertainty, and on these questions the upgrades added cost but no right answers.

### Unseen, 20 questions

| Policy | Right | 95% range | Est. $ / 100 q (runs) | + pre-flight | + scan | MB scanned / q | vs always L3 on (gained / lost, p) | Setups picked |
|---|---|---|---|---|---|---|---|---|
| Always L0 reasoning off | 3/20 | 5%-36% | est. $0.04 | - | est. $0.08 | 81 | +0 / -15, p = 6.1e-05 | L0 reasoning off 20 |
| Always L2 reasoning off | 19/20 | 76%-99% | est. $0.14 | - | est. $0.17 | 51 | +1 / -0, p = 1 | L2 reasoning off 20 |
| Always L3 reasoning on | 18/20 | 70%-97% | est. $0.49 | - | est. $0.52 | 51 | - | L3 reasoning on 20 |
| Threshold router (90%) | 19/20 | 76%-99% | est. $0.16 | est. $0.24 | est. $0.27 | 48 | +1 / -0, p = 1 | L2 reasoning off 17, L2 reasoning on 2, L3 reasoning off 1 |
| Value router ($1.00) | 18/20 | 70%-97% | est. $0.21 | est. $0.30 | est. $0.32 | 41 | +0 / -0, p = 1 | L3 reasoning off 9, L2 reasoning off 5, L3 reasoning on 3, L2 reasoning on 3 |
| Value router ($1.00) + scan limit 1.0 GB | 18/20 | 70%-97% | est. $0.21 | est. $0.30 | est. $0.32 | 41 | +0 / -0, p = 1 | L3 reasoning off 9, L2 reasoning off 5, L3 reasoning on 3, L2 reasoning on 3 |
| Oracle (upper bound) | 20/20 | 84%-100% | est. $0.13 | - | est. $0.16 | 59 | +2 / -0, p = 0.5 | L2 reasoning off 12, L0 reasoning off 3, L1 reasoning off 2, L3 reasoning off 2, L2 reasoning on 1 |

**Unseen: the value router (with pre-flight cost) vs always L3 reasoning on: the same number of right answers, est. $0.20 less per 100 questions; vs always L2 reasoning off: 1 fewer right answer (within noise, McNemar p = 1), est. $0.16 more per 100 questions.**

![Router vs fixed setups](figures/router.png)

### Value of a right answer

What the value router picks when a right answer is worth more or less (bank, out-of-fold, with the scan limit and pre-flight cost).

| Value of a right answer | Right | Est. $ / 100 q (+ pre-flight) | Setups picked |
|---|---|---|---|
| $0.01 | 97/100 | est. $0.21 | L2 reasoning off 54, L3 reasoning off 43, L0 reasoning off 2, L1 reasoning off 1 |
| $0.10 | 96/100 | est. $0.26 | L3 reasoning off 56, L2 reasoning off 35, L2 reasoning on 6, L3 reasoning on 2, L1 reasoning on 1 |
| $1.00 | 97/100 | est. $0.36 | L3 reasoning off 41, L2 reasoning off 23, L2 reasoning on 19, L3 reasoning on 15, L1 reasoning on 2 |
| $10.00 | 98/100 | est. $0.41 | L3 reasoning off 35, L2 reasoning on 27, L3 reasoning on 19, L2 reasoning off 17, L1 reasoning on 2 |

### Scan limits

All 960 logged runs (bank and unseen, every setup). "Over" = the run's SQL would scan more than the limit (BigQuery dry run). The draft columns check the pre-flight scan estimate (the draft SQL, one per question) against those runs: caught = both over; missed = only the real SQL over; false alarm = only the draft over.

| Limit | Runs over | Right answers lost | MB not scanned | Questions blocked pre-flight | Draft caught | Draft missed | Draft false alarm |
|---|---|---|---|---|---|---|---|
| 100 MB | 219 | 101 | 38,090 | 36 | 156 | 63 | 132 |
| 200 MB | 48 | 28 | 12,228 | 9 | 32 | 16 | 40 |
| 300 MB | 13 | 6 | 4,339 | 3 | 8 | 5 | 16 |
| 1.0 GB | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

The largest logged scan is 371 MB, so the 1.0 GB default never blocks on this data; it is a guard against a runaway query on a bigger warehouse.

**The scan limit fails open when the dry run fails.** 62 of 960 logged runs ran SQL whose BigQuery dry run was rejected (the DuckDB SQL, translated to BigQuery, did not type-check, for example a TIMESTAMP literal compared with a DATETIME column). With no estimate the limit cannot check the query and lets it run; on BigQuery itself `maximum_bytes_billed` still caps every real query.

### Limits

- Replayed on logged runs: each setup ran once per question, so a router's outcome is that one run.
- Run-time blocks keep the logged token cost (the answer call would not happen), a small over-count.
- 100 bank and 20 unseen questions, one model, fake data; differences of a few right answers are within noise (see the McNemar p).
<!-- router:end -->
