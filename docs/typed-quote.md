# Typed-question quotes

Written by `python scripts/export_estimator.py`. Do not edit by hand.

The Ask page can price a question you type. It runs in the browser: no backend, no API key, no LLM call. It gives a price, not an answer, and it can't check how much data the query would scan. Dollar figures are estimates: tokens x the public paid price.

## How good are the prices?

| Test | Total tokens: median error | Est. $: median error | Est. $ inside the 80% range |
|---|---:|---:|---:|
| Bank, 100 questions, held-out folds: this estimator | 5% | 12% | 82% |
| Bank, 100 questions, held-out folds: per-setup averages | 8% | 18% | 78% |
| 20 unseen questions: this estimator | 5% | 10% | 83% |
| 20 unseen questions: per-setup averages | 5% | 13% | 87% |

The saved pre-flight model (`preflight/model.json`) also reads a draft SQL written by an LLM call. The browser can't make that call, so this is a smaller model trained without it, on the same logged runs. Question tokens are approximated as one per word, digit or mark.

**Chance right is not predicted here.** Without the draft SQL it barely beats plain averages. The page shows each setup's measured accuracy on the 100 bank questions, and uses it for the verdict and the best pick. The best pick follows the rule in `scripts/analyze.py` (`best_value`): a green verdict and a real gain by McNemar's test. Accuracy is the same for every question, so the pick rarely changes.

"Right" can mean correctly declining: the bank's vague questions are graded right when the agent says the data can't answer.

## The off-topic check

If no word in a question points to one of the five tables, the page says "I don't recognize this as a question about the insurance data." and shows no price until you press "Price it anyway". It is a plain word check, so it can be wrong.

- **The 120 logged questions:** it stops 1: Q096, "How much commission did we pay to brokers in 2025?" (a correct stop: the data has no answer). It passes the other 11 of 12 logged questions the data can't answer, because they use our words.
- **A separate list of 42 questions** (`questions/guard_check.csv`), written before the check was run on it. The check was not changed afterwards.

| Kind | Questions | Handled correctly |
|---|---:|---:|
| Plainly off-topic | 14 | 14 |
| Off-topic, but reuses one of our words | 16 | 0 |
| Answerable, in different words | 12 | 8 |

Off-topic questions it priced anyway:

- What's the claim to fame of Texas?
- What is the best chat app for a small team?
- How do I open a jar of pickles?
- Which country has the highest standard of living?
- Who called the fire department last night?
- What is the fastest wind speed ever recorded?
- How much water should I drink each day?
- Is honesty the best policy?
- What was the cause of World War I?
- How do I reset my email password?
- Which active volcanoes are in Hawaii?
- What does a glass of orange juice cost in Florida?
- Who were the founding members of The Beatles?
- What phone has the best camera?
- Where was Abraham Lincoln born?
- How do I get a premium parking spot in Ohio?

Answerable questions it wrongly stopped:

- How many customers do we have in Georgia?
- How much money did we send out in Q1 2026?
- How many accounts were opened in 2024?
- What share of our auto business is in New York?
