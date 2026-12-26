"""Export the typed-question price estimator for the static site. 0 LLM calls, no network.

    python scripts/export_estimator.py

Trains the "no draft" pre-flight model on the logged bank runs, with question tokens approximated from the
text (preflight/typed.py), and tests it on held-out folds and on the 20 unseen questions. Writes:
- frontend/public/data/estimator.json: the model, word lists, each setup's measured accuracy, test results
- frontend/tests/fixtures/typed_cases.json: Python's numbers, which frontend/src/data/estimator.ts must match
- docs/typed-quote.md: how good the prices are, and how the off-topic check did
Reads logs/runs.duckdb read-only. Does not touch preflight/model.json, docs/results.md or the other exports.
Dollar figures are ESTIMATES (tokens x public paid price).
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402

from common.config import load_config, resolve  # noqa: E402
from data.generate import STATES  # noqa: E402
from meter.log import model_price  # noqa: E402
from preflight import features as F  # noqa: E402
from preflight import model as M  # noqa: E402
from preflight import typed as T  # noqa: E402
from questions.check_gold import read_bank  # noqa: E402
from scripts.analyze import best_value, compare, frontier, name, wilson  # noqa: E402

VALUES = (0.01, 0.10, 1.00, 10.00)
ODD = ("", "   ", "hi", "?", "claims", "CLAIMS IN TX", "claims in tx", "how many claims\n\nin   2025 ?",
       "Total payout > $5,000 in Q2 2025, by state (TX/CA)?", "claims " * 40, "How many claims were longer than 30 days?")


def token_error(pred) -> float:
    a = (pred["actual_input_total"] + pred["actual_out_think"]).to_numpy(float)
    e = (pred["input_total"] + pred["out_think"]).to_numpy(float)
    return float(np.median(np.abs(e - a) / a))


def measured(pred) -> dict:
    m = M.metrics(pred)
    return {"n": m["n"], "tokens_mdape": token_error(pred), "usd_mdape": m["est_usd"]["mdape"],
            "usd_coverage": m["est_usd"]["coverage"]}


def build(cfg: dict, db: Path) -> dict:
    model = cfg["models"][cfg["grid"]["model"]]
    saved = M.load(resolve("preflight/model.json"))
    base, offset = saved["base_tokens"], saved["offset"]
    bank = {q["id"]: q["question"] for q in read_bank()}
    unseen = {q["id"]: q["question"] for q in read_bank(resolve("questions/unseen.csv"))}
    runs = M.load_runs(db, model)

    def tokens(_qid, text, lv):
        return base[lv] + offset[lv] + T.approx_tokens(text)

    rows = M.build_rows(runs[runs["question_id"].isin(bank)], bank, tokens)
    urows = M.build_rows(runs[runs["question_id"].isin(unseen)], unseen, tokens)
    actual = ["correct", "out_think", "input_total", "calls", "est_usd"]

    fitted = T.slim(M.fit_model(rows, use_draft=False, n_boot=0), rows, base, offset)
    u = urows.copy()
    for c, (lo, hi) in fitted["range"].items():
        u[c] = u[c].clip(lo, hi)
    truth = urows[actual].add_prefix("actual_")
    tests = {
        "bank": measured(M.cross_validate(rows, M.fit_model, model, use_draft=False, n_boot=0)),
        "bank_averages": measured(M.cross_validate(rows, M.fit_baseline, model)),
        "unseen": measured(M.predict(fitted, u, model).join(truth)),
        "unseen_averages": measured(M.predict(M.fit_baseline(rows), urows, model).join(truth)),
    }

    df = runs[runs["question_id"].isin(bank)]
    setups = []
    for lv, rs in M.SETUPS:
        s = df[(df["level"] == lv) & (df["reasoning"] == rs)]
        lo, hi = wilson(int(s["correct"].sum()), len(s))
        setups.append({"level": lv, "reasoning": rs, "name": name(lv, rs), "n": len(s),
                       "right": int(s["correct"].sum()), "lo": lo, "hi": hi, "tokens": float(s["tokens"].mean()),
                       "usd": float(s["est_usd"].mean())})
    rowsv = [{**s, "acc": s["right"] / s["n"]} for s in setups]
    real = [[bool(compare(df, a, b, 1.0)["real"]) if a is not b else False for b in rowsv] for a in rowsv]
    return {"model": model, "fitted": fitted, "tests": tests, "setups": setups, "real": real, "df": df,
            "bank": bank, "unseen": unseen, "rows": rowsv}


def typed_case(q: str, B: dict) -> dict:
    """What the page shows for q, from the Python reference."""
    text = T.clean(q)
    pred = T.predict(text, B["fitted"], B["model"])
    rows = [{**s, "tokens": round(p["input_total"] + p["out_think"]), "usd": p["est_usd"]}
            for s, (_, p) in zip(B["rows"], pred.iterrows())]
    front, _ = frontier(rows)
    return {"q": q, "approx_tokens": T.approx_tokens(text), "off_topic": T.off_topic(text),
            "features": list(F.question_features(text).values()),
            "tokens": [[r["tokens"], round(p["input_total_lo"] + p["out_think_lo"]),
                        round(p["input_total_hi"] + p["out_think_hi"])] for r, (_, p) in zip(rows, pred.iterrows())],
            "est_usd": [[float(f"{p[c]:.12g}") for c in ("est_usd", "est_usd_lo", "est_usd_hi")]
                        for _, p in pred.iterrows()],
            "picks": [best_value(B["df"], front, v)["name"] for v in VALUES]}


def site_file(B: dict) -> dict:
    f = B["fitted"]
    pin, pout = model_price(B["model"], dt.date.today())
    return {
        "model": B["model"], "price_per_1m": [pin, pout], "max_chars": T.MAX_CHARS,
        "longest_logged": max(len(q) for q in (*B["bank"].values(), *B["unseen"].values())),
        "base_tokens": f["base_tokens"], "offset": f["offset"], "range": f["range"],
        "design": {"mean": f["design"]["mean"], "std": f["design"]["std"]},
        "regs": {t: f["regs"][t] for t in ("input_total", "out_think")},
        "quantiles": {t: f["quantiles"][t] for t in ("input_total", "out_think")},
        "features": list(F.QUESTION_FEATURES), "keywords": F.KEYWORDS, "tables": F.TABLE_WORDS,
        "state_names": sorted(F.STATE_NAMES), "state_codes": sorted(STATES), "months": list(F.MONTHS),
        "stop": sorted(F.STOP), "vocab": sorted(F.schema_vocab()),
        "setups": [{k: s[k] for k in ("level", "reasoning", "name", "n", "right", "lo", "hi")} for s in B["setups"]],
        "real": B["real"], "tests": B["tests"],
    }


def guard_results(B: dict) -> dict:
    with open(resolve("questions/guard_check.csv"), encoding="utf-8") as fh:
        listed = [(r["kind"], r["question"]) for r in csv.DictReader(fh)]
    logged = [q for p in ("questions/bank.csv", "questions/unseen.csv") for q in read_bank(resolve(p))]
    vague = [q for q in logged if q["difficulty"] == "vague"]  # the data can't answer these; declining is right
    return {"listed": [(k, q, T.off_topic(q)) for k, q in listed], "logged_n": len(logged), "vague_n": len(vague),
            "stopped": [(q["id"], q["question"], q in vague) for q in logged if T.off_topic(q["question"])]}


def render(B: dict, G: dict) -> str:
    def pct(x):
        return f"{x * 100:.0f}%"
    t = B["tests"]
    rows = [("Bank, 100 questions, held-out folds: this estimator", t["bank"]),
            ("Bank, 100 questions, held-out folds: per-setup averages", t["bank_averages"]),
            ("20 unseen questions: this estimator", t["unseen"]),
            ("20 unseen questions: per-setup averages", t["unseen_averages"])]
    kinds = {"offtopic": "Plainly off-topic", "reuses_words": "Off-topic, but reuses one of our words",
             "answerable": "Answerable, in different words"}
    L = ["# Typed-question quotes", "",
         "Written by `python scripts/export_estimator.py`. Do not edit by hand.", "",
         "The Ask page can price a question you type. It runs in the browser: no backend, no API key, no LLM "
         "call. It gives a price, not an answer, and it can't check how much data the query would scan. "
         "Dollar figures are estimates: tokens x the public paid price.", "",
         "## How good are the prices?", "",
         "| Test | Total tokens: median error | Est. $: median error | Est. $ inside the 80% range |",
         "|---|---:|---:|---:|"]
    L += [f"| {n} | {pct(m['tokens_mdape'])} | {pct(m['usd_mdape'])} | {pct(m['usd_coverage'])} |" for n, m in rows]
    L += ["", "The saved pre-flight model (`preflight/model.json`) also reads a draft SQL written by an LLM call. "
          "The browser can't make that call, so this is a smaller model trained without it, on the same logged "
          "runs. Question tokens are approximated as one per word, digit or mark.", "",
          "**Chance right is not predicted here.** Without the draft SQL it barely beats plain averages. The page "
          "shows each setup's measured accuracy on the 100 bank questions, and uses it for the verdict and the "
          "best pick. The best pick follows the rule in `scripts/analyze.py` (`best_value`): a green verdict and "
          "a real gain by McNemar's test. Accuracy is the same for every question, so the pick rarely changes.", "",
          "\"Right\" can mean correctly declining: the bank's vague questions are graded right when the agent says "
          "the data can't answer.", "",
          "## The off-topic check", "",
          "If no word in a question points to one of the five tables, the page says \"I don't recognize this as "
          "a question about the insurance data.\" and shows no price until you press \"Price it anyway\". It is a plain "
          "word check, so it can be wrong.", "",
          f"- **The {G['logged_n']} logged questions:** it stops {len(G['stopped'])}: "
          + "; ".join(f"{i}, \"{q}\" ({'a correct stop: the data has no answer' if v else 'a wrong stop'})"
                      for i, q, v in G["stopped"])
          + f". It passes the other {G['vague_n'] - sum(v for *_, v in G['stopped'])} of {G['vague_n']} logged "
          "questions the data can't answer, because they use our words.",
          f"- **A separate list of {len(G['listed'])} questions** (`questions/guard_check.csv`), written before the "
          "check was run on it. The check was not changed afterwards.", "",
          "| Kind | Questions | Handled correctly |", "|---|---:|---:|"]
    for k, label in kinds.items():
        g = [x for x in G["listed"] if x[0] == k]
        ok = [x for x in g if x[2] == (k != "answerable")]
        L.append(f"| {label} | {len(g)} | {len(ok)} |")
    L += ["", "Off-topic questions it priced anyway:", ""]
    L += [f"- {q}" for k, q, stop in G["listed"] if k != "answerable" and not stop]
    L += ["", "Answerable questions it wrongly stopped:", ""]
    L += [f"- {q}" for k, q, stop in G["listed"] if k == "answerable" and stop]
    return "\n".join(L) + "\n"


def main() -> int:
    if resolve("logs/grid.lock").exists():
        print("grid is running (logs/grid.lock); try again after it stops")
        return 1
    B = build(load_config(), resolve("logs/runs.duckdb"))
    G = guard_results(B)
    out = resolve("frontend/public/data/estimator.json")
    out.write_text(json.dumps(site_file(B), separators=(",", ":"), allow_nan=False), encoding="utf-8")
    logged = [*B["bank"].values(), *B["unseen"].values()]
    front, beaten = frontier(B["rows"])
    fx = {"values": VALUES, "logged": len(logged),
          "frontier": {"rows": [{k: r[k] for k in ("name", "usd", "acc")} for r in B["rows"]],
                       "front": [r["name"] for r in front], "beaten": beaten},
          "cases": [typed_case(q, B) for q in (*logged, *(q for _, q, _ in G["listed"]), *ODD)]}
    fp = resolve("frontend/tests/fixtures/typed_cases.json")
    fp.write_text(json.dumps(fx, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    resolve("docs/typed-quote.md").write_text(render(B, G), encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size / 1e3:.0f} KB), {fp} ({len(fx['cases'])} cases), docs/typed-quote.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
