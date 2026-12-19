# Dev log

One dated entry per work session. Numbers come from the logs, the data, or test runs.
Dollar figures are estimates (tokens x public paid price).

## 2026-12-18: Phases 1-4 kickoff

### Phase 1: setup and fake data
Commits: `865fc26` project setup; `47b20b9` fake data generator and DuckDB/BigQuery loader;
`9198d7a` point config at BigQuery project `token-roi`.
- Fake insurance warehouse: members 300,000; policies 500,000; claims 5,500,000;
  payments 5,482,146; service_calls 1,000,000.
- BigQuery sandbox size 0.97 GB (claims 545 MB, payments 327 MB); local DuckDB copy 303 MB.
- `claims` integer-range partitioned on `claim_month` (YYYYMM): 35 partitions. Integer ranges
  instead of DATE partitions because the sandbox expires date partitions after 60 days.

### Phase 2: context file and question bank
Commits: `49f3656` .env loader and model ping; `a5410a5` context file, 20-question draft, BigQuery
runner; `6fa917d` retry with backoff on 429/503; `dd5fe92` partition `payments` by
`payment_month` (35 partitions) and add `member_id`; `eed562e` expand bank to 100.
- `warehouse/schema_docs.yaml` holds the four context levels (L0 names, L1 descriptions and
  samples, L2 business definitions, L3 three worked examples).
- Question bank: 100 questions (30 easy, 40 medium, 20 hard, 10 vague or impossible); 44 count,
  21 sum, 17 average, 8 list, 10 cannot_answer. 64 are count or sum questions with a data trap.
- Gold answers: 83 match on DuckDB and BigQuery; 7 were not run on BigQuery because their dry
  run was over the per-query limit; 10 have no answer by design.
- The trap changes the answer in 77 questions (median gap between naive and correct SQL 1.5%).
- BigQuery billed so far: 3.55 GB over 84 queries, inside the free 1 TB per month.

### Phase 3: agent and meter
Commits: `9a461fe` sqlglot read-only SQL guard; `6735f6a` context builder and Gemini wrapper
(cache, daily cap, rate limit, retries); `e653ed1` run log and cost estimate with sourced prices;
`cfc420b` end-to-end agent run with grading and logging.
- Gemini 3.x rejects `thinking_budget=0`; reasoning off uses `thinking_level: minimal`.
- Test run, 10 questions at L0 and L3, reasoning off, 40 Gemini calls:
  L0 1/10 right, 7,674 tokens, $0.0042 est.; L3 10/10 right, 38,382 tokens, $0.0139 est.
- Most L0 errors were guessed values (`claim_month = 3` instead of `202503`, `'Michigan'`
  instead of `'MI'`) or missed traps (duplicates, test accounts).
- Tests: 177 passed.

### Phase 4: grid kickoff
Commits: `6e0eb44` count LLM requests per Pacific day, add reasoning-on (`thinking_level: high`);
`72b2fad` resumable grid runner with free BigQuery dry-run bytes, status script, daily task wrapper.
- Grid: 100 questions x L0-L3 x reasoning off/on = 800 runs on the main model; limits 13
  requests/min and 450/day (free tier 15 and 500).
- Smoke test: 5 questions, 40 runs, 68 requests; resume rerun made 0 calls. Tests: 194 passed.
- First full day: 166 runs, stopped cleanly at the cap with 224/800 done; 5 temporary 503s
  retried; about 1.98 calls per run.
- Accuracy so far: L0 off 4/34, L0 on 5/26, L1 off 6/26, L1 on 19/26, L2 off 24/26, L2 on 25/26,
  L3 off 32/34, L3 on 23/26. Avg per run: L0 off 702 tokens, $0.00037 est.; L3 off 3,845
  tokens, $0.0014 est.; reasoning on costs about 4-15x more per run.
