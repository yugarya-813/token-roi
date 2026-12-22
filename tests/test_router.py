import datetime as dt

import pandas as pd
import pytest

from agent.llm import LLMResult
from agent.run import DuckDBEngine, run_question
from common.config import load_config
from preflight import model as M
from router.policy import choose, pick_index, scan_check
from warehouse.load import load_duckdb

CFG = load_config()
SQL = "SELECT COUNT(*) FROM claims WHERE claim_month = 202503"


def _setup(name, p, usd, lvl="L2", rs=False):
    return {"name": name, "level": lvl, "reasoning": rs, "total_tokens": 1000,
            "chance_right": [p, max(0, p - 0.1), min(1, p + 0.05)], "est_usd": [usd, usd * 0.8, usd * 1.2]}


# ---------------------------------------------------------------- choose / pick_index

def test_value_rule_picks_highest_expected_value():
    ps, usds = [0.5, 0.9], [0.001, 0.003]
    assert pick_index(ps, usds, value=1.0) == 1          # 0.897 > 0.499
    assert pick_index(ps, usds, value=0.001) == 0        # -0.0005 > -0.0021: a cheap answer wins


def test_value_rule_tie_goes_to_the_cheaper_setup():
    assert pick_index([0.501, 0.5], [0.002, 0.001], value=1.0) == 1  # both 0.499


def test_high_value_buys_accuracy_low_value_buys_cheap():
    ps, usds = [0.2, 0.6, 0.95], [0.0004, 0.001, 0.005]
    assert pick_index(ps, usds, value=100.0) == 2
    assert pick_index(ps, usds, value=0.0001) == 0


def test_threshold_rule_matches_phase7_route():
    rows = []
    for q, ps in {"A": [0.5, 0.92, 0.95, 0.99], "B": [0.1, 0.3, 0.5, 0.6]}.items():
        for (lv, rs), p, usd in zip(M.SETUPS[:4], ps, [0.001, 0.002, 0.003, 0.004]):
            rows.append({"question_id": q, "level": lv, "reasoning": rs, "p": p, "est_usd": usd})
    pred = pd.DataFrame(rows)
    want = M.route(pred, 0.9)
    for q, g in pred.groupby("question_id"):
        g = g.reset_index(drop=True)
        i = pick_index(g["p"].tolist(), g["est_usd"].tolist(), value=1.0, rule="threshold", threshold=0.9)
        w = want[want["question_id"] == q].iloc[0]
        assert (g.iloc[i]["level"], g.iloc[i]["reasoning"]) == (w["level"], w["reasoning"])


def test_unknown_rule_is_refused():
    with pytest.raises(ValueError):
        pick_index([0.5], [0.001], value=1.0, rule="vibes")


def test_choose_gives_a_reason_sentence():
    setups = [_setup("L0 reasoning off", 0.2, 0.0004, "L0"), _setup("L2 reasoning off", 0.95, 0.0013),
              _setup("L2 reasoning on", 0.952, 0.0054, "L2", True)]
    c = choose(setups, value=1.0)
    assert not c["blocked"] and c["pick"]["name"] == "L2 reasoning off"
    assert c["reason"].startswith("Picked L2 reasoning off: about 95% likely right")
    assert "Versus L2 reasoning on" in c["reason"] and "Not worth it" in c["reason"]  # +0.2 points for $0.0041
    assert [r["name"] for r in c["ranking"]][0] == "L2 reasoning off"
    rich = choose(setups, value=10.0)
    assert rich["pick"]["name"] == "L2 reasoning on" and "Versus L2 reasoning off" in rich["reason"]


def test_preflight_scan_block_from_draft_bytes():
    setups = [_setup("L2 reasoning off", 0.95, 0.0013)]
    c = choose(setups, value=1.0, max_scan_bytes=100_000_000, scan_bytes=250_000_000)
    assert c["blocked"] and c["pick"] is None
    assert "about 250 MB, over your 100 MB limit" in c["reason"] and "No setup is run" in c["reason"]
    assert not choose(setups, value=1.0, max_scan_bytes=100_000_000, scan_bytes=None)["blocked"]


@pytest.mark.parametrize("n, limit, blocked, words", [
    (50_000_000, 100_000_000, False, "under your 100 MB limit"),
    (100_000_000, 100_000_000, False, "under"),            # equal to the limit is allowed
    (1_200_000_000, 1_000_000_000, True, "about 1.2 GB, over your 1.0 GB limit"),
    (None, 1_000_000_000, False, "No scan estimate"),
    (5_000_000_000, None, False, "No scan limit"),
])
def test_scan_check(n, limit, blocked, words):
    r = scan_check(n, limit)
    assert r["blocked"] is blocked and words in r["reason"]


# ---------------------------------------------------------------- run_question scan guard

class FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)

    def resolve_model(self, m):
        return "gemini-3.5-flash-lite"

    def generate(self, prompt, model=None, reasoning=False, json_mode=False):
        return LLMResult(self.replies.pop(0), "gemini-3.5-flash-lite", 1000, 50, 0, 200)


class CountingEngine:
    name = "duckdb"

    def __init__(self, inner):
        self.inner, self.calls = inner, 0

    def run(self, sql):
        self.calls += 1
        return self.inner.run(sql)


@pytest.fixture(scope="module")
def engine(small_data, tmp_path_factory):
    out, _ = small_data
    db = tmp_path_factory.mktemp("w") / "w.duckdb"
    load_duckdb(out, db)
    return DuckDBEngine(db)


def _q(engine):
    return {"id": "QX", "question": "How many claims in March 2025?", "difficulty": "easy", "answer_type": "count",
            "gold_answer": str(engine.run(SQL)["rows"][0][0])}


def test_scan_over_the_limit_is_never_run(engine):
    q, eng = _q(engine), CountingEngine(engine)
    llm = FakeLLM([f"```sql\n{SQL}\n```"])
    row = run_question(q, "L2", llm=llm, engine=eng, cfg=CFG, today=dt.date(2026, 12, 22),
                       dry_run=lambda sql: 2_000_000_000, max_scan_bytes=1_000_000_000)
    assert eng.calls == 0 and row["correct"] is False and row["llm_calls"] == 1 and row["sql_retries"] == 0
    assert row["error"].startswith("ScanTooLarge") and row["bytes_estimated"] == 2_000_000_000


def test_scan_under_the_limit_runs_normally(engine):
    q, eng = _q(engine), CountingEngine(engine)
    llm = FakeLLM([f"```sql\n{SQL}\n```", f'{{"answer": {q["gold_answer"]}}}'])
    row = run_question(q, "L2", llm=llm, engine=eng, cfg=CFG, today=dt.date(2026, 12, 22),
                       dry_run=lambda sql: 40_000_000, max_scan_bytes=1_000_000_000)
    assert eng.calls == 1 and row["correct"] is True and row["error"] is None
    assert row["bytes_estimated"] == 40_000_000


def test_failed_dry_run_does_not_block_when_allowed(engine):
    q = _q(engine)

    def broken(sql):
        raise RuntimeError("no network")
    llm = FakeLLM([f"```sql\n{SQL}\n```", f'{{"answer": {q["gold_answer"]}}}'])
    row = run_question(q, "L2", llm=llm, engine=engine, cfg=CFG, dry_run=broken, max_scan_bytes=1)
    assert row["correct"] is True and row["bytes_estimated"] is None and "no network" in row["dry_run_error"]


@pytest.mark.parametrize("dry_run, words", [
    (lambda sql: (_ for _ in ()).throw(RuntimeError("Correlated subqueries are not supported")),
     "BigQuery dry run failed: Correlated subqueries are not supported"),
    (None, "no dry run available"),
])
def test_unchecked_scan_is_blocked_by_default(engine, dry_run, words):
    q, eng = _q(engine), CountingEngine(engine)
    llm = FakeLLM([f"```sql\n{SQL}\n```"])
    row = run_question(q, "L2", llm=llm, engine=eng, cfg=CFG, dry_run=dry_run, max_scan_bytes=1_000_000_000,
                       block_unchecked=True)
    assert eng.calls == 0 and row["correct"] is False and row["sql_retries"] == 0
    assert row["error"].startswith("ScanUnchecked") and words in row["error"]
    assert "not run because the scan limit is on" in row["error"]


def test_no_scan_limit_never_blocks_unchecked(engine):
    q, eng = _q(engine), CountingEngine(engine)
    llm = FakeLLM([f"```sql\n{SQL}\n```", f'{{"answer": {q["gold_answer"]}}}'])
    row = run_question(q, "L2", llm=llm, engine=eng, cfg=CFG, dry_run=None, block_unchecked=True)
    assert eng.calls == 1 and row["correct"] is True


def test_adhoc_question_is_not_graded(engine):
    q = {"id": "adhoc", "question": "How many claims in March 2025?", "difficulty": "", "answer_type": None,
         "gold_answer": None}
    llm = FakeLLM([f"```sql\n{SQL}\n```", '{"answer": 5}'])
    row = run_question(q, "L2", llm=llm, engine=engine, cfg=CFG)
    assert row["correct"] is None and row["answer"] == "5"


# ---------------------------------------------------------------- eval_router

def _pred():
    """2 questions x 8 setups. Q1: only L2/L3 right. Q2: everything right except L0 off."""
    rows = []
    for q in ("Q1", "Q2"):
        for i, (lv, rs) in enumerate(M.SETUPS):
            right = (lv in ("L2", "L3")) if q == "Q1" else not (lv == "L0" and not rs)
            usd = 0.0005 * (1 + M.LEVELS.index(lv)) * (4 if rs else 1)
            rows.append({"question_id": q, "level": lv, "reasoning": rs, "p": 0.9 if right else 0.2, "est_usd": usd,
                         "actual_correct": int(right), "actual_est_usd": usd,
                         "actual_bytes": 50_000_000 * (1 + i), "draft_bytes": 60_000_000})
    return pd.DataFrame(rows)


def test_eval_router_policies_by_hand(tmp_path):
    from scripts.eval_router import evaluate, render, write_section, START, END
    R = evaluate(_pred(), None, value=1.0, limit=1_000_000_000, threshold=0.9, overhead_usd=0.001,
                 scan_price=6.25)
    by = {p["policy"]: p for p in R["bank"]}
    l2 = by["Always L2 reasoning off"]
    assert (l2["right"], l2["n"]) == (2, 2) and l2["usd_100"] == pytest.approx(0.0015 * 100)
    v = by["Value router ($1.00)"]
    # Q1 -> L2 off (cheapest p = 0.9 setup), Q2 -> L1 off: both right
    assert v["right"] == 2 and v["usd_pre_100"] == pytest.approx(v["usd_100"] + 0.001 * 100)
    orc = by["Oracle (upper bound)"]
    assert all(orc["right"] >= p["right"] for p in R["bank"])
    assert all(orc["usd_100"] <= p["usd_100"] for p in R["bank"] if p["right"] == orc["right"])
    md = tmp_path / "results.md"
    md.write_text(f"intro\n{START}\nSTALE-SECTION\n{END}\nafter\n", encoding="utf-8")
    write_section(md, render({**R, "date": "2026-12-22", "unseen": None}))
    text = md.read_text(encoding="utf-8")
    assert text.count(START) == 1 and "STALE-SECTION" not in text and text.endswith("after\n") and "Oracle" in text


def test_scan_limit_blocks_preflight_and_at_run_time():
    from scripts.eval_router import apply_scan_limit, scan_sweep
    f = pd.DataFrame([{"question_id": "Q1", "level": "L2", "reasoning": False, "actual_correct": 1,
                       "actual_est_usd": 0.001, "actual_bytes": 80e6, "draft_bytes": 300e6},
                      {"question_id": "Q2", "level": "L2", "reasoning": False, "actual_correct": 1,
                       "actual_est_usd": 0.001, "actual_bytes": 300e6, "draft_bytes": 50e6}])
    g = apply_scan_limit(f, 200_000_000)
    assert g["blocked"].tolist() == ["pre-flight", "run time"]
    assert g["actual_correct"].tolist() == [0, 0] and g["actual_est_usd"].tolist() == [0.0, 0.001]
    s = scan_sweep(f, [200_000_000])[0]
    assert (s["over"], s["right_lost"], s["caught"], s["missed"], s["false_alarm"]) == (1, 1, 0, 1, 1)


def test_unchecked_scan_is_blocked_in_the_replay():
    from scripts.eval_router import apply_scan_limit
    f = pd.DataFrame([{"question_id": "Q1", "level": "L2", "reasoning": False, "actual_correct": 1,
                       "actual_est_usd": 0.001, "actual_bytes": None, "draft_bytes": None, "unchecked": True},
                      {"question_id": "Q2", "level": "L2", "reasoning": False, "actual_correct": 1,
                       "actual_est_usd": 0.001, "actual_bytes": 5e6, "draft_bytes": None, "unchecked": False}])
    assert apply_scan_limit(f, 1_000_000_000)["blocked"].tolist() == ["run time", ""]
    assert apply_scan_limit(f, 1_000_000_000, block_unchecked=False)["blocked"].tolist() == ["", ""]
    assert apply_scan_limit(f, None)["blocked"].tolist() == ["", ""]     # no limit, no scan check


def test_recheck_summary_and_scan_check_lines():
    from scripts.eval_router import error_kind, recheck_summary, scan_check_lines
    bad = "400 POST https://x/jobs?prettyPrint=false: No matching signature for operator >= for argument types: "
    rc = pd.DataFrame([
        {"old_error": bad + "TIMESTAMP, DATETIME. Signature", "recheck_bytes": 10e6, "recheck_error": None, "correct": 1},
        {"old_error": bad + "DATETIME, TIMESTAMP. Signature", "recheck_bytes": 20e6, "recheck_error": None, "correct": 0},
        {"old_error": "Correlated subqueries that reference other tables are not supported", "recheck_bytes": None,
         "recheck_error": "Correlated subqueries that reference other tables are not supported", "correct": 1},
    ])
    assert error_kind(bad + "TIMESTAMP, DATETIME.") == "DATETIME vs TIMESTAMP"
    s = recheck_summary(rc)
    assert (s["before"], s["fixed"], s["still"], s["right_still"]) == (3, 2, 1, 1)
    assert s["kinds"][0] == {"kind": "DATETIME vs TIMESTAMP", "before": 2, "fixed": 2, "still": 0}
    text = "\n".join(scan_check_lines({"recheck": s, "dry_fail": (3, 960)}))
    assert "3 of 960 logged runs" in text and "| **All** | **3** | **2** | **1** |" in text
    assert "correlated subquery" in text and "With the scan limit on, it is not run." in text
