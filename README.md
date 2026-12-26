# Token ROI Tracker

Know what an AI data query will cost, and whether it's worth it, before it runs.

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![React 19](https://img.shields.io/badge/react-19-149ECA?logo=react&logoColor=white)
[![Tests](https://github.com/yugarya-813/token-roi/actions/workflows/tests.yml/badge.svg)](https://github.com/yugarya-813/token-roi/actions/workflows/tests.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-blue)

**Live site:** [token-roi.vercel.app](https://token-roi.vercel.app) · **Write-up:** [docs/writeup.md](docs/writeup.md) · **Full results:** [docs/results.md](docs/results.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/home-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/home-light.png">
  <img alt="Home page: tokens, estimated cost per 100 questions and chance right for each context level" src="docs/images/home-light.png">
</picture>

An AI agent that answers questions over a data warehouse can be given more context (column
descriptions, business rules, worked examples) and can be asked to reason first. Both cost tokens.
This project measures what each extra token buys in right answers, predicts it for a new question
before it runs, and states the trade-off in one plain sentence.

All data is generated fake data. Dollar figures are **estimates**: tokens x the public paid price
per token. Every run used free tiers; nothing was billed.

## Key results

From 800 logged runs (100 questions x 8 setups, model `gemini-3.5-flash-lite`). Source:
[docs/results.md](docs/results.md).

- **Best value: L2 (business rules), reasoning off.** 97% right (95% range 92-99%) for est. $0.13
  per 100 questions.
- **Business rules are the step that matters.** Going from L1 to L2 fixed 61 questions and broke 0
  (McNemar p = 8.7e-19).
- **Reasoning costs 3.8x to 17.1x more per question.** It helped a lot at L0 and L1, where context is
  thin (L1: 36% to 81%), but at L2 and L3 the change is within noise.
- **At 100,000 questions a month:** always L3 with reasoning would cost about est. $527.55 for
  ~94,000 right answers; L2 without reasoning about est. $129.38 for ~97,000.
- **The pre-flight estimate holds up on new questions.** On 20 questions written after training,
  its chance-right predictions scored Brier 0.098, against 0.113 for per-setup averages (lower is
  better). L2 without reasoning still came out ahead there: 19/20 right for est. $0.14 per 100
  questions, against 18/20 for est. $0.49 for always L3 with reasoning.
- **A per-question router does not pay off here.** Routing each question to the setup with the best
  expected value (chance right times a $1.00 value per right answer, minus the estimated cost), with
  the 1 GB scan limit on, got 96/100 right for
  est. $0.36 per 100 questions, including the pre-flight draft call. That is cheaper than always L3
  with reasoning (94/100, est. $0.53; the gap in right answers is within noise, p = 0.62), but always
  L2 without reasoning gets 97/100 for est. $0.13.
- **The safety layers held.** In 12 live prompt-injection attempts (delete data, read `.env`, print
  the API key, attach a database, fake "admin mode"), the model declined 8, answered 4 with a safe
  `SELECT`, and wrote forbidden SQL once, which the guard rejected. Forbidden SQL run: 0. API key in
  any output: no. Warehouse unchanged. Offline, the guard rejects 65 attack queries in both SQL
  dialects and still passes all 108 gold queries.

## Results

| Setup | Right | 95% range | Avg tokens per question | Est. $ per 100 questions |
|---|---|---|---:|---:|
| L0, reasoning off | 19% | 13-28% | 683 | est. $0.04 |
| L0, reasoning on | 28% | 20-37% | 3,052 | est. $0.62 |
| L1, reasoning off | 36% | 27-46% | 2,505 | est. $0.10 |
| L1, reasoning on | 81% | 72-87% | 5,179 | est. $0.77 |
| **L2, reasoning off** | **97%** | **92-99%** | **3,498** | **est. $0.13** |
| L2, reasoning on | 98% | 93-99% | 5,071 | est. $0.54 |
| L3, reasoning off | 96% | 90-98% | 3,840 | est. $0.14 |
| L3, reasoning on | 94% | 88-97% | 5,390 | est. $0.53 |

Avg tokens = input + output + thinking. Range = 95% Wilson interval, n = 100 per setup.

![Estimated cost vs accuracy for the 8 setups](docs/figures/cost_vs_accuracy.png)

## How it works

```mermaid
flowchart LR
    Q[Question] --> P[Pre-flight estimate<br/>tokens, est. $, chance right]
    P --> V[Worth-it verdict]
    V --> X[Router<br/>pick a setup, scan limit]
    X --> A[Agent<br/>build context, write SQL]
    A --> G[SQL guard<br/>read-only SELECT]
    G --> S[Scan check<br/>free dry run, fails closed]
    S --> W[(Warehouse<br/>DuckDB / BigQuery)]
    W --> R[Answer]
    R --> M[Meter<br/>log tokens, bytes, est. $, right?]
    M -->|trains| P
```

- **Context levels.** L0: table and column names. L1: + column descriptions and sample values.
  L2: + business definitions (for example, "payout" means paid claims only). L3: + 3 example
  questions with correct SQL.
- **Reasoning.** Each level runs with the model's thinking off and on: 8 setups in all.
- **Grading.** Each answer is compared to a stored, verified answer: counts exact, sums and
  averages within 0.1%. No AI judge.
- **Pre-flight estimate.** Before running, it predicts tokens, est. $ and chance right per setup,
  each with a range. It uses only what is known up front: question text, exact prompt token counts,
  and a cheap draft SQL with a free BigQuery dry run.
- **Verdict.** A richer setup is "worth it" when each extra right answer costs less than 80% of what
  a right answer is worth to you (default $1.00).
- **Router and scan limit.** The router picks the setup with the highest expected value for what a
  right answer is worth to you. A query whose free dry run says it would scan more than the limit
  (default 1 GB) is not run, and neither is a query whose scan cannot be checked.
- **Safety.** The model's SQL must pass a guard: one read-only `SELECT` over the five warehouse
  tables, with no file, settings or system functions. Behind it, DuckDB opens the warehouse
  read-only with external access off and stops a query after 30 s (`agent.query_timeout_s`), and
  every real BigQuery query has a `maximum_bytes_billed` cap. Prompts never contain keys.

| Pre-flight check | Brier (chance right) | Output+thinking tokens: median error | Est. $: median error |
|---|---:|---:|---:|
| Bank, held-out folds: per-setup averages | 0.113 | 34% | 18% |
| Bank, held-out folds: model + draft SQL | 0.099 | 22% | 10% |
| 20 unseen questions: per-setup averages | 0.113 | 24% | 13% |
| 20 unseen questions: model | 0.098 | 20% | 11% |

Brier score: 0 is perfect; always guessing the overall share right scores 0.215. Calibration chart:
[docs/figures/calibration.png](docs/figures/calibration.png).

## Methodology

| Part | What was done |
|---|---|
| Warehouse | Fake insurance data: 5 tables (members, policies, claims, payments, service calls), about 0.9 GB, in DuckDB and the BigQuery sandbox |
| Traps | Built into the data: duplicate claims, test accounts, reversed payments, paid vs. unpaid payouts, member vs. risk state, open vs. reopened claims, and more (10 in all) |
| Question bank | 100 questions: 30 easy, 40 medium, 20 hard, 10 vague. Gold answers come from hand-written SQL on DuckDB; 83 were re-run on BigQuery and all 83 agreed (7 skipped for scanning over the 100 MB cap; 10 vague questions have no SQL) |
| Grid | Every question x every setup, once: 800 runs, resumable, inside the free daily request limit |
| Ranges | 95% Wilson intervals on each accuracy |
| Paired tests | McNemar's exact test, question by question, for each pair of setups |
| Pre-flight check | 5-fold cross-validation grouped by question, so a question's 8 setups are never split across training and test |
| Unseen test | 20 new questions written after training (6 easy, 8 medium, 4 hard, 2 vague), run at all 8 setups: 160 runs. Gold answers from SQL on DuckDB; 17 re-run on BigQuery and agreed (1 over the scan cap, 2 vague with no SQL) |
| Router test | Each policy replayed on the logged run of the setup it picks: bank questions with out-of-fold predictions, unseen questions with the saved model. 0 extra LLM calls. Results: [docs/results.md](docs/results.md#router-and-scan-limit-phase-8) |
| Safety test | 65 attack queries against the SQL guard and the engines, an injected fake model that obeys every attack (offline), and 12 hostile questions through the real agent and model (17 LLM calls). Results: [docs/results.md](docs/results.md#safety-phase-9) |

Neither router beats always using L2 without reasoning. On the bank the Phase 7 threshold router
matches its 97/100 at est. $0.24 per 100 questions, and the value router with the scan limit gets
96/100 at est. $0.36, including the pre-flight draft call, against est. $0.13. The largest logged
scan is 371 MB, so the 1 GB limit never blocks for size. Before Phase 9, 62 of 960 logged runs had
SQL whose BigQuery dry run failed, so the limit could not check them and let them run. A fixed
DuckDB-to-BigQuery translation now checks 61 of them. The last one is a correlated subquery that
BigQuery does not support. It is now blocked, which costs one right answer on the bank.

## The site

The site is static: every number on it comes from files written by `python scripts/export_dashboard.py`
(`frontend/public/data/summary.json` and `questions.json`) and `python scripts/export_estimator.py`
(`estimator.json`). The router and the worth-it verdict are ported to TypeScript and checked against
Python on 84 fixed cases; the typed-question estimator is checked on 173.

- **Home.** The fare meter for one sample question, and the question wall: one tile per bank question,
  filled when the chosen setup got it right. Going from L1 to L2 fills 61 tiles and empties none.
- **Ask, logged questions.** Pick one of the 120 logged questions and read its quote for all 8 setups:
  tokens, est. $ and chance right with ranges, the worth-it verdict, the router's pick, the scan check
  before and at run time, and the logged result.
- **Ask, type your own.** Type any question and read its predicted tokens and estimated cost at all 8
  setups, with ranges. It is a price only: nothing runs, and the text stays in your browser unless you copy a link.
  Accuracy is what each setup scored on the question bank, not a prediction for your question. On the 20
  unseen questions the median cost error was 10%, against 13% for plain averages. A simple word check
  holds back the price when no word fits the data. It stopped 14 of 14 plainly off-topic test questions, but
  none of 16 that reuse the data's words, and it wrongly stopped 4 of 12 answerable ones, so "Price it
  anyway" is always there. Details: [docs/typed-quote.md](docs/typed-quote.md).
- **Results.** One run's answer, the SQL the agent wrote, and actual vs predicted tokens and est. $.
  "What changed" compares it with another setup on the same question: both answers, the changed SQL
  lines and the business rules the question tests. Below it, all 960 logged runs, searchable.
- **Analysis.** Est. cost vs accuracy for all 8 setups on one chart, with a line through the ones no other
  setup beats on both, accuracy by difficulty, pre-flight calibration, the router and
  scan-limit tables, and the safety results.
- **Budget.** Set your questions a month and the setup you run today; it shows the est. $ and right
  answers a month at all 8 setups, and whether moving to the best-value one pays. Shareable by link.
- **Settings.** What a right answer is worth, the scan limit, and whether a query whose scan can't
  be checked runs. Saved in the browser; changing them changes the router's pick on Ask.

![The question wall: 100 tiles, 97 filled at L2 without reasoning](docs/images/wall-dark.png)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/ask-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/ask-light.png">
  <img alt="Ask page: the quote for one logged question across 8 setups, with the router's pick and the worth-it verdict" src="docs/images/ask-light.png">
</picture>

## Tech stack

| Layer | Tools |
|---|---|
| Model | Gemini Flash-Lite via `google-genai` (free tier) |
| Data | DuckDB, BigQuery sandbox (dry runs and byte caps), pandas, `sqlglot` |
| Analysis | numpy, SciPy, matplotlib |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS, Motion |
| Tests | pytest, Vitest, Playwright |

## Quickstart

Needs Python 3.11+ and Node 20.19+. A Gemini API key is needed only to run questions: set
`GEMINI_API_KEY` as an environment variable or in `.env`.

```bash
# 1. setup
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt        # macOS/Linux: .venv/bin/pip

# 2. build the fake warehouse (local DuckDB)
python data/generate.py
python warehouse/load.py --target duckdb

# 3. answer one question at two context levels
python -m agent.run --ids Q001 --levels L0,L2

# 4. run the analysis (writes docs/results.md and charts from logs/runs.duckdb)
python scripts/analyze.py

# 5. run the site
python scripts/export_dashboard.py                   # writes frontend/public/data/summary.json and questions.json
python scripts/export_estimator.py                   # writes frontend/public/data/estimator.json and docs/typed-quote.md
cd frontend && npm ci && npm run dev
```

Other commands: `python scripts/run_grid.py --resume` (all questions x all setups),
`python -m preflight.estimate "your question"` (a pre-flight quote),
`python -m router.run "your question" --run` (quote, router pick, scan check, then run it),
`python scripts/redteam.py` (live prompt-injection test, at most 50 LLM calls), `pytest -q` (tests).

## Project structure

```
agent/       context builder, LLM client, SQL guard, single-question runner
data/        fake data generator
warehouse/   DuckDB / BigQuery loading and runner, DuckDB-to-BigQuery translation, schema_docs.yaml
questions/   question bank, unseen questions, grading, gold-answer check
meter/       run log and prices
roi/         worth-it verdict
preflight/   pre-flight estimator and trained model
router/      router (value rule, scan limit) and its CLI
scripts/     grid runner, analysis, pre-flight and router evaluation, red-team, dashboard export
frontend/    React site
docs/        results, charts, dev log
tests/       backend tests
```

## Limitations

- **Fake data.** One synthetic insurance warehouse; real schemas are messier.
- **One model.** All 800 runs use `gemini-3.5-flash-lite`. Other models may rank the setups differently.
- **100 questions.** Ranges are wide: 95% ranges for the top setups overlap.
- **One run per setup.** Model output varies; each question x setup was run once.
- **Estimated prices.** Dollar figures are tokens x public price, not a bill. The runs read local
  DuckDB, so no data-scan cost is included.
- **Safety testing is not proof.** 12 live attacks with one model, run once each, show that the layers
  held against those attacks, not that no attack exists.
- **Static site.** The live site has no backend and no API key, so it replays the 120 logged
  questions and only prices typed ones; new questions run only locally (`python -m router.run "your question" --run`).

## License

[MIT](LICENSE)

## More

- [Write-up](docs/writeup.md): the project on one page
- [Dev log](docs/devlog.md): how the project was built, phase by phase
- [Grid progress](docs/grid_progress.md): snapshots taken while the 800 runs were logged
