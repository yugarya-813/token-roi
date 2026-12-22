import duckdb
import pandas as pd
import pytest

from agent.llm import LLMResult
from agent.run import DuckDBEngine
from common.config import load_config
from meter.log import RunLog
from scripts.analyze import (FIGURES, analyze, attach_bank, best_value, compare, frontier, level_check, mcnemar,
                             recheck_sql, setup_table, wilson)
from scripts.run_grid import run_grid
from warehouse.load import load_duckdb

CFG = load_config()
SQL = "SELECT COUNT(*) FROM claims WHERE claim_month = 202503"
LEVELS = ["L0", "L1", "L2", "L3"]


# ------------------------------------------------------------ statistics

def test_wilson_known_values():
    lo, hi = wilson(5, 10)
    assert lo == pytest.approx(0.2366, abs=1e-4) and hi == pytest.approx(0.7634, abs=1e-4)
    lo, hi = wilson(0, 10)
    assert lo == 0 and hi == pytest.approx(0.2775, abs=1e-4)
    lo, hi = wilson(10, 10)
    assert lo == pytest.approx(0.7225, abs=1e-4) and hi == 1
    assert wilson(0, 0) == (0.0, 1.0)


def test_mcnemar_exact():
    assert mcnemar(0, 0) == 1.0
    assert mcnemar(5, 5) == 1.0
    assert mcnemar(0, 9) == pytest.approx(2 / 512)       # 2 * 0.5**9
    assert mcnemar(1, 0) == 1.0
    assert mcnemar(2, 10) == mcnemar(10, 2) == pytest.approx(0.0386, abs=1e-4)


# ------------------------------------------------------------ toy data

def toy_df(correct: dict) -> pd.DataFrame:
    """correct: (level, reasoning) -> list of bools, one per question. Cost rises with level and reasoning."""
    rows = []
    for (lv, r), cs in correct.items():
        for i, c in enumerate(cs):
            cost = (LEVELS.index(lv) + 1) * 0.001 * (5 if r else 1)
            rows.append({"question_id": f"Q{i:03d}", "level": lv, "reasoning": r, "correct": c,
                         "input_tokens": 1000 * (LEVELS.index(lv) + 1), "output_tokens": 50,
                         "thinking_tokens": 2000 if r else 0,
                         "tokens": 1000 * (LEVELS.index(lv) + 1) + 50 + (2000 if r else 0),
                         "est_usd": cost, "bytes_estimated": 1e6, "llm_calls": 2, "sql_retries": 0,
                         "latency_ms": 1500, "error": "", "sql": SQL, "answer": "1", "gold_answer": "1",
                         "created_at": pd.Timestamp("2026-12-20")})
    return pd.DataFrame(rows)


def ten(k: int) -> list[bool]:
    return [True] * k + [False] * (10 - k)


TOY = {("L0", False): ten(2), ("L0", True): ten(3), ("L1", False): ten(4), ("L1", True): ten(4),
       ("L2", False): ten(9), ("L2", True): ten(10), ("L3", False): ten(9), ("L3", True): ten(8)}


def test_frontier_and_beaten():
    rows = setup_table(toy_df(TOY), LEVELS, [False, True])
    front, beaten = frontier(rows)
    assert [r["name"] for r in front] == ["L0 reasoning off", "L1 reasoning off", "L2 reasoning off",
                                          "L2 reasoning on"]
    assert beaten["L3 reasoning off"] == "L2 reasoning off"   # same accuracy, costs more
    assert beaten["L0 reasoning on"] == "L1 reasoning off"    # cheaper and more accurate
    assert "L2 reasoning on" not in beaten


def test_compare_flips_breakeven_and_no_gain():
    df = toy_df(TOY)
    rows = {(r["level"], r["reasoning"]): r for r in setup_table(df, LEVELS, [False, True])}
    c = compare(df, rows[("L1", False)], rows[("L2", False)], 1.0)
    assert (c["gained"], c["lost"], c["paired_n"]) == (5, 0, 10)
    assert c["breakeven"] == pytest.approx((0.003 - 0.002) / 0.5)
    assert c["verdict"].color == "green"
    none = compare(df, rows[("L2", False)], rows[("L3", False)], 1.0)
    assert none["breakeven"] is None and none["verdict"].color == "red"


def test_best_value_needs_green_and_real():
    big = {k: v * 10 for k, v in TOY.items()}   # 100 questions: L1 -> L2 is real, L2 off -> on is +10
    df = toy_df(big)
    rows = setup_table(df, LEVELS, [False, True])
    front, _ = frontier(rows)
    assert best_value(df, front, 1.0)["name"] == "L2 reasoning on"           # +10 of 100 is real (p < 0.05)
    df_small = toy_df(TOY)
    rows_s = setup_table(df_small, LEVELS, [False, True])
    front_s, _ = frontier(rows_s)
    assert best_value(df_small, front_s, 1.0)["name"] == "L2 reasoning off"  # L0->L2 is 7-0 (p=0.016); off->on is 1-0
    assert best_value(df_small, front_s, 1.0, need_real=False)["name"] == "L2 reasoning on"


def test_level_check():
    df = toy_df({("L0", False): [True, False, False], ("L1", False): [True, False, False],
                 ("L2", False): [True, True, False], ("L3", False): [True, True, False]})
    bank = [{"id": "Q000", "question": "a", "difficulty": "easy", "expected_level": "L2", "traps": ""},
            {"id": "Q001", "question": "b", "difficulty": "easy", "expected_level": "L2", "traps": ""},
            {"id": "Q002", "question": "c", "difficulty": "easy", "expected_level": "L1", "traps": ""}]
    out = level_check(attach_bank(df, bank), LEVELS, False)
    assert out["counts"] == {"match": 1, "lower": 1, "higher": 0, "never": 1}
    assert out["cross"][("L2", "L0")] == 1 and out["cross"][("L1", "never")] == 1


# ------------------------------------------------------------ end to end

class SplitLLM:
    """Right at L2/L3, wrong at L0/L1."""
    daily_cap = 450

    def __init__(self, gold):
        self.gold, self.left = gold, 10_000

    def resolve_model(self, m):
        return CFG["models"]["main"]

    def calls_left_today(self):
        return self.left

    def generate(self, prompt, model=None, reasoning=False, json_mode=False):
        self.left -= 1
        if not json_mode:
            self.rich = "## Business definitions" in prompt
        ans = self.gold if self.rich else self.gold + 1
        text = f'{{"answer": {ans}}}' if json_mode else f"```sql\n{SQL}\n```"
        return LLMResult(text, CFG["models"]["main"], 3000 if self.rich else 400, 20, 0, 50)


@pytest.fixture(scope="module")
def wh(small_data, tmp_path_factory):
    out, _ = small_data
    db = tmp_path_factory.mktemp("wa") / "w.duckdb"
    load_duckdb(out, db)
    return db


def test_recheck_flags_wrong_case_and_guard(wh):
    con = duckdb.connect(str(wh), read_only=True)
    try:
        rc = recheck_sql("SELECT SUM(paid_amount) FROM claims WHERE product = 'Auto' AND claim_month > 0", con)
        assert rc["note"] == "NULL"
        assert len(rc["flags"]) == 1 and "the data has 'auto'" in rc["flags"][0]
        assert recheck_sql("DELETE FROM claims", con)["note"].startswith("rejected by sql_guard")
    finally:
        con.close()


def test_lock_means_db_never_opened(tmp_path):
    lock = tmp_path / "grid.lock"
    lock.write_text("{}")
    msgs = []
    missing = tmp_path / "nope.duckdb"
    assert analyze(missing, tmp_path / "r.md", tmp_path / "f", lock, log=msgs.append) is False
    assert not missing.exists() and not (tmp_path / "r.md").exists()
    assert "grid is running" in msgs[0]


def test_end_to_end(wh, tmp_path):
    gold = DuckDBEngine(wh).run(SQL)["rows"][0][0]
    bank = [{"id": f"Q00{i}", "question": f"Q{i}?", "difficulty": d, "answer_type": "count",
             "expected_level": "L2", "traps": "exclude_duplicates", "gold_answer": str(gold)}
            for i, d in enumerate(["easy", "medium", "hard"])]
    log = RunLog(tmp_path / "runs.duckdb")
    run_grid(bank=bank, cfg=CFG, llm=SplitLLM(gold), engine=DuckDBEngine(wh), log=log, out=lambda m: None)
    md, figs = tmp_path / "docs" / "results.md", tmp_path / "docs" / "figures"
    prices = {"gemini": {CFG["models"]["main"]: {"input_per_1m": 0.3, "output_per_1m": 2.5,
                                                 "checked_on": "2026-12-18"}},
              "bigquery": {"confirmed": False}}
    assert analyze(tmp_path / "runs.duckdb", md, figs, tmp_path / "grid.lock", local_db=wh, bank=bank, cfg=CFG,
                   prices=prices, log=lambda m: None)
    text = md.read_text(encoding="utf-8")
    for h in ["## Summary", "## All 8 setups", "## Cost vs accuracy", "## Paired comparisons",
              "## Worth-it verdicts", "## By difficulty", "## By trap", "## expected_level check",
              "## The error runs", "## At scale", "## Limits"]:
        assert h in text, h
    summary = text.split("## Summary")[1].split("##")[0]
    assert 1 <= summary.count("\n- ") <= 5
    assert "est. $" in text and "estimates" in text
    assert "No error runs." in text
    assert "](figures/cost_vs_accuracy.png)" in text
    for f in FIGURES:
        assert (figs / f).stat().st_size > 1000


def test_other_question_sets_stay_out_and_preflight_block_is_kept(wh, tmp_path):
    from scripts.analyze import PRE_END, PRE_START, ROUTER_END, ROUTER_START, SAFETY_END, SAFETY_START
    gold = DuckDBEngine(wh).run(SQL)["rows"][0][0]
    qs = [{"id": i, "question": f"{i}?", "difficulty": "easy", "answer_type": "count", "expected_level": "L2",
           "traps": "", "gold_answer": str(gold)} for i in ("Q001", "Q002", "U01")]
    log = RunLog(tmp_path / "runs.duckdb")
    run_grid(bank=qs, cfg=CFG, llm=SplitLLM(gold), engine=DuckDBEngine(wh), log=log, out=lambda m: None)
    md = tmp_path / "results.md"
    md.write_text(f"old\n{PRE_START}\nKEEP ME\n{PRE_END}\n\n{ROUTER_START}\nROUTER TOO\n{ROUTER_END}\n"
                  f"\n{SAFETY_START}\nSAFE TOO\n{SAFETY_END}\n", encoding="utf-8")
    prices = {"gemini": {CFG["models"]["main"]: {"input_per_1m": 0.3, "output_per_1m": 2.5}}, "bigquery": {}}
    assert analyze(tmp_path / "runs.duckdb", md, tmp_path / "figures", tmp_path / "grid.lock", bank=qs[:2], cfg=CFG,
                   prices=prices, log=lambda m: None)
    text = md.read_text(encoding="utf-8")
    assert "(16 runs, 2 questions" in text and "U01" not in text
    assert text.count(PRE_START) == 1 and "KEEP ME" in text and not text.startswith("old")
    assert text.count(ROUTER_START) == 1 and "ROUTER TOO" in text and text.index(PRE_START) < text.index(ROUTER_START)
    assert text.count(SAFETY_START) == 1 and "SAFE TOO" in text and text.index(ROUTER_START) < text.index(SAFETY_START)
