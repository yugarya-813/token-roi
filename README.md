# Token ROI Tracker

Before an AI agent answers a data-analysis question, this tool predicts what the answer will cost
(tokens, data scanned, estimated dollars) and how likely it is to be right for each setup. Then it
says, in one plain sentence, whether the extra cost of a richer setup is worth it.

> "Out of 100 questions like this, basic gets 70 right for $0.03 and rich gets 90 right for $0.09.
> The extra $0.06 buys 20 more right answers ($0.003 each). Worth it."

## Why it matters
AI agents that query a data warehouse spend money in two places: model tokens and data scanned.
Giving the model more context (column descriptions, business rules, worked examples) costs more
tokens but often gets more answers right. Today you find out what a question cost only after it
ran. This project estimates the cost and the chance of a right answer **before execution**, so a
team can pick the cheapest setup that is good enough and block queries that would scan too much data.

All numbers come from logged runs. Dollar figures are **estimates** (tokens x the public paid
price, plus BigQuery bytes x the on-demand price); the project itself runs at zero cost on free
tiers. All member data is generated fake insurance data.

## How it works
```
question
  -> preflight/  predict cost + chance of a right answer per setup (before running)
  -> roi/        worth-it verdict comparing setups
  -> router/     pick the setup the verdict favors; block huge scans
  -> agent/      build context -> LLM writes SQL -> SQL guard -> run -> LLM answers
  -> meter/      log actual tokens, calls, bytes, latency, est. $, right or wrong
  -> logs train preflight/
api/ (FastAPI) serves this to frontend/ (React)
```
- **Setups compared:** 4 context levels (L0 table and column names only ... L3 with business rules
  and example questions), each with model reasoning off or on.
- **Model:** Gemini Flash-Lite (free tier). **Warehouse:** BigQuery sandbox (about 1 GB of fake
  data) with a local DuckDB copy.
- **Safety:** the agent may only run a single read-only `SELECT`; every real BigQuery query has a
  byte cap, and data-scan size is measured with free dry runs.
- **Grading:** each answer is compared to a stored correct answer (counts exact, sums and averages
  within 0.1%). No AI judge.

## How to run
Needs Python 3.11+, a Gemini API key in `.env` (`GEMINI_API_KEY`), and for BigQuery a
`gcloud auth application-default login`.
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
python data/generate.py && python warehouse/load.py        # build the fake warehouse
python -m agent.run --ids Q001 --levels L0,L3               # answer one question at two levels
python scripts/run_grid.py --resume                         # all questions x all setups (resumable)
python scripts/grid_status.py                               # progress and accuracy so far
pytest -q                                                   # tests
```
The grid stays inside the free daily request limit: it stops at the cap and resumes the next
day. `scripts/run_grid_daily.ps1` is the entry point for a once-a-day Windows scheduled task.

## Status (2026-12-19)
Phase 4 of 10: measuring every question at every setup.
- Done: fake warehouse (5 tables, about 1 GB), 100-question bank with checked answers, the agent
  with SQL guard and cost meter, and the grid runner.
- Grid: 224 of 800 runs logged; about 2.5 more days at the free daily limit.
- Early accuracy (L0 is names only, L2 adds business rules), from the runs so far:
  L0 12-19% right, L1 23-73%, L2 92-96%, L3 89-94%. Per run, L0 costs about $0.0004 (est.) and
  L2/L3 without reasoning about $0.0013-0.0014 (est.).
- Next: ROI analysis and the worth-it verdict, then the pre-flight estimator, router, safety
  tests, and the web app.

Progress snapshots: [docs/grid_progress.md](docs/grid_progress.md). Work log: [docs/devlog.md](docs/devlog.md).
