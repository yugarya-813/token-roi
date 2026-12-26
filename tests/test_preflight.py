import json
import types

import numpy as np
import pandas as pd
import pytest

from agent import context as ctx
from agent.llm import LLM, DailyCapReached
from common.config import load_config
from preflight import model as M
from preflight.estimate import quote
from preflight.features import DRAFT_FEATURES, QUESTION_FEATURES, draft_features, question_features
from preflight.linear import group_kfold, logistic_fit, ridge_fit
from preflight.tokens import PromptTokens
from questions.check_gold import read_bank

CFG = load_config()
NAME = CFG["models"]["main"]
LEAKY = {"difficulty", "traps", "expected_level", "gold_answer", "gold_sql", "naive_sql", "answer_type"}


# ------------------------------------------------------------ features

def test_question_features_values():
    f = question_features("What was the total payout on auto claims for Texas members in Q3 2026?")
    assert f["has_quarter"] == f["has_state"] == f["n_years"] == 1
    assert f["kw_payout"] == f["kw_sum"] == f["kw_member"] == 1
    assert f["kw_count"] == 0 and f["n_tables"] == 2  # claims + members
    g = question_features("How many active home policies does each member in CA hold, within 30 days?")
    assert g["kw_count"] == g["kw_status"] == g["kw_per"] == g["has_state"] == g["has_date_window"] == 1
    v = question_features("What is the average household income of our members?")
    assert v["n_unknown_words"] >= 2  # "household", "income" are not in the schema
    assert set(f) == set(QUESTION_FEATURES)


def test_no_leakage_features_only_see_question_text():
    assert not LEAKY & set(QUESTION_FEATURES) and not LEAKY & set(DRAFT_FEATURES)
    design_cols = set(M.Design(use_draft=True).base_cols)
    assert not LEAKY & design_cols
    bank = read_bank()[:5]
    runs = pd.DataFrame([{"question_id": q["id"], "level": lv, "reasoning": r, "correct": True, "output_tokens": 10,
                          "thinking_tokens": 0, "input_tokens": 100, "llm_calls": 2, "est_usd": 0.001}
                         for q in bank for lv, r in M.SETUPS])
    tok = lambda qid, t, lv: 100  # noqa: E731
    full = M.build_rows(runs, {q["id"]: q["question"] for q in bank}, tok)
    # changing the leaky bank columns cannot change anything: build_rows only receives the text
    assert not LEAKY & set(full.columns)


def test_draft_features():
    assert draft_features(None)["draft_missing"] == 1
    d = draft_features({"declined": False, "sql": "SELECT 1 FROM a JOIN b ON 1=1 JOIN c ON 1=1", "bytes": 9_000_000,
                        "dry_error": None})
    assert d["draft_joins"] == 2 and d["draft_dry_error"] == 0 and d["draft_log_mb"] == pytest.approx(1.0)
    assert draft_features({"declined": True, "sql": None, "bytes": None})["draft_dry_error"] == 0
    assert draft_features({"declined": False, "sql": "SELECT", "bytes": None, "dry_error": "x"})["draft_dry_error"] == 1


# ------------------------------------------------------------ linear pieces

def test_group_kfold_keeps_groups_together():
    groups = np.repeat([f"Q{i}" for i in range(23)], 8)
    seen = []
    for tr, te in group_kfold(groups, 5):
        assert not set(groups[tr]) & set(groups[te])
        for g in set(groups[te]):
            assert (groups[te] == g).sum() == 8
        seen.extend(te)
    assert sorted(seen) == list(range(len(groups)))


def test_logistic_fit_is_at_the_optimum():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(300, 3))
    y = (X @ [1.5, -1, 0] + rng.normal(size=300) > 0).astype(float)
    w, b = logistic_fit(X, y, C=1.0)
    p = 1 / (1 + np.exp(-(X @ w + b)))
    grad_w = X.T @ (p - y) + w / 1.0
    assert np.abs(grad_w).max() < 1e-5 and abs(np.sum(p - y)) < 1e-5  # intercept unpenalized
    assert w[0] > 0.8 and w[1] < -0.5


def test_ridge_fit_matches_least_squares_at_zero_alpha():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(50, 4))
    y = X @ [1, 2, 0, -1] + 3 + rng.normal(scale=0.1, size=50)
    w, b = ridge_fit(X, y, 1e-9)
    ref = np.linalg.lstsq(np.hstack([X, np.ones((50, 1))]), y, rcond=None)[0]
    assert np.allclose(w, ref[:4], atol=1e-6) and b == pytest.approx(ref[4], abs=1e-6)


# ------------------------------------------------------------ tokens

def test_prompt_tokens_base_plus_count():
    count = lambda text: len(text.split())  # noqa: E731
    pt = PromptTokens(count, offset={"L2": -1})
    q = "How many claims were filed in 2025?"
    assert pt(q, "L0") == count(ctx.sql_prompt("", "L0")) + count(q)
    assert pt(q, "L2") == count(ctx.sql_prompt("", "L2")) + count(q) - 1


class FakeModels:
    def __init__(self):
        self.calls = 0

    def count_tokens(self, model, contents):
        self.calls += 1
        return types.SimpleNamespace(total_tokens=len(contents))


def test_count_tokens_cached_and_ledgered(tmp_path):
    client = types.SimpleNamespace(models=FakeModels())
    llm = LLM(CFG, client=client, cache_dir=tmp_path / "c", ledger_path=tmp_path / "l.jsonl", log=lambda *a: None)
    assert llm.count_tokens("hello") == 5 and llm.count_tokens("hello") == 5
    assert client.models.calls == 1
    rows = [json.loads(x) for x in (tmp_path / "l.jsonl").read_text().splitlines()]
    assert [r["kind"] for r in rows] == ["count_tokens", "result"]  # reserved, then its outcome
    assert rows[1]["ok"] and rows[1]["id"] == rows[0]["id"] and llm.calls_today() == 1
    llm.daily_cap = 1  # the counted request uses up the cap
    with pytest.raises(DailyCapReached):
        llm.count_tokens("other text")


# ------------------------------------------------------------ model, router, quote

def synthetic_rows(n_q=40, seed=3):
    rng = np.random.default_rng(seed)
    bank = read_bank()[:n_q]
    qs = {q["id"]: q["question"] for q in bank}
    runs = []
    for q in bank:
        hard = rng.random() < 0.3
        for lv, r in M.SETUPS:
            p = [0.1, 0.4, 0.95, 0.95][M.LEVELS.index(lv)] - (0.3 if hard else 0) + (0.1 if r else 0)
            out = 80 + (1500 if r else 0) * rng.uniform(0.5, 1.5)
            inp = [600, 2400, 3400, 3800][M.LEVELS.index(lv)] * rng.uniform(1.8, 2.2)
            runs.append({"question_id": q["id"], "level": lv, "reasoning": r, "correct": rng.random() < p,
                         "output_tokens": 80, "thinking_tokens": out - 80, "input_tokens": inp,
                         "llm_calls": 2, "est_usd": (inp * 0.3 + out * 2.5) / 1e6})
    drafts = {qid: {"declined": False, "sql": "SELECT 1", "bytes": int(rng.integers(1e6, 1e8)), "dry_error": None}
              for qid in qs}
    return M.build_rows(pd.DataFrame(runs), qs, lambda qid, t, lv: 400 + 1000 * M.LEVELS.index(lv), drafts)


def test_model_predictions_and_ranges_are_ordered():
    rows = synthetic_rows()
    fitted = M.fit_model(rows, use_draft=True, n_boot=10)
    pred = M.predict(fitted, rows, NAME)
    for t in ("p", "out_think", "input_total", "est_usd"):
        assert (pred[t + "_lo"] <= pred[t] + 1e-12).all() and (pred[t] <= pred[t + "_hi"] + 1e-12).all(), t
    assert pred["p"].between(0, 1).all()
    # level matters: L2 predicted above L0 on average
    assert pred[pred["level"] == "L2"]["p"].mean() > pred[pred["level"] == "L0"]["p"].mean()
    cv = M.cross_validate(rows, M.fit_baseline, NAME)
    m = M.metrics(cv)
    assert 0 <= m["brier"] <= 1 and 0 <= m["out_think"]["coverage"] <= 1
    assert sum(b["n"] for b in M.calibration(cv)) == len(rows)


def test_router_picks_cheapest_confident_else_best():
    pred = pd.DataFrame([
        {"question_id": "a", "setup": 0, "p": 0.5, "est_usd": 0.001},
        {"question_id": "a", "setup": 4, "p": 0.92, "est_usd": 0.002},
        {"question_id": "a", "setup": 5, "p": 0.99, "est_usd": 0.005},
        {"question_id": "b", "setup": 0, "p": 0.2, "est_usd": 0.001},
        {"question_id": "b", "setup": 7, "p": 0.6, "est_usd": 0.006},
    ])
    r = M.route(pred, 0.9).set_index("question_id")["setup"]
    assert r["a"] == 4 and r["b"] == 7


def test_quote_shape_without_network(tmp_path):
    rows = synthetic_rows()
    fitted = {**M.fit_model(rows, use_draft=True, n_boot=10), "model_name": NAME, "offset": {"L0": -1},
              "base_tokens": {}, "threshold": 0.9, "draft_cost_usd": 0.0008}
    counts = []

    def count(text):
        counts.append(text)
        return len(text.split())

    q = quote("How many open claims in Texas in Q2 2025?", count=count, fitted=fitted, cfg=CFG,
              draft=lambda question: {"declined": False, "sql": "SELECT 1", "bytes": 10**7, "dry_error": None})
    assert len(q["setups"]) == 8 and q["setups"][0]["verdict"] is None
    assert all(s["verdict"]["color"] in ("green", "yellow", "red") for s in q["setups"][1:])
    for s in q["setups"]:
        lo_mid_hi = s["est_usd"]
        assert lo_mid_hi[1] <= lo_mid_hi[0] <= lo_mid_hi[2]
        assert s["chance_right"][1] <= s["chance_right"][0] <= s["chance_right"][2]
    assert "estimate" in q["estimate_note"] and q["pick"] in {s["name"] for s in q["setups"]}
    assert sum(1 for c in counts if "Question" not in c) == 1  # one count of the question itself


# ------------------------------------------------------------ results section

def test_write_section_replaces_between_markers(tmp_path):
    from scripts.eval_preflight import END, START, write_section
    md = tmp_path / "r.md"
    md.write_text("# R\n\n## Limits\n- x\n", encoding="utf-8")
    write_section(md, f"{START}\nA\n{END}")
    write_section(md, f"{START}\nB\n{END}")
    text = md.read_text(encoding="utf-8")
    assert text.count(START) == 1 and "\nB\n" in text and "\nA\n" not in text and text.startswith("# R")


def test_gold_note_reads_the_check_report(tmp_path):
    from scripts.eval_preflight import gold_note
    rep = tmp_path / "unseen_gold_check.csv"
    rep.write_text("id,bq_ran,duckdb_bq_agree\nU01,yes,yes\nU02,cached,yes\nU03,no (dry run over limit),\nU04,,\n",
                   encoding="utf-8")
    note = gold_note(rep)
    assert "2 re-run on BigQuery and agreed" in note
    assert "U03 DuckDB only" in note and "1 vague with no SQL" in note
    assert gold_note(tmp_path / "missing.csv") == "gold answers checked on DuckDB"
