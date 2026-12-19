import json
import os

import duckdb
import pandas as pd
import pytest

from agent.llm import DailyCapReached, LLMResult
from agent.run import DuckDBEngine
from common.config import load_config
from common.retry import RetryGaveUp
from meter.log import RunLog
from scripts.grid_status import status
from scripts.run_grid import (GridLock, GridLocked, backfill_bytes, days_left, grid_plan, pid_alive,
                              run_grid)
from warehouse.load import load_duckdb

CFG = load_config()
SQL = "SELECT COUNT(*) FROM claims WHERE claim_month = 202503"


class FakeLLM:
    """Always writes SQL then answers with the gold value; counts real calls against a cap."""
    daily_cap = 450

    def __init__(self, gold, left=1000, fail_after=None, exc=DailyCapReached):
        self.gold, self.left, self.calls, self.fail_after, self.exc = gold, left, 0, fail_after, exc

    def resolve_model(self, m):
        return "gemini-3.5-flash-lite"

    def calls_left_today(self):
        return self.left

    def calls_today(self):
        return 0

    def generate(self, prompt, model=None, reasoning=False, json_mode=False):
        if self.fail_after is not None and self.calls >= self.fail_after:
            raise self.exc("quota")
        self.calls += 1
        self.left -= 1
        text = f'{{"answer": {self.gold}}}' if json_mode else f"```sql\n{SQL}\n```"
        return LLMResult(text, "gemini-3.5-flash-lite", 500, 20, 30 if reasoning else 0, 100)


@pytest.fixture(scope="module")
def engine(small_data, tmp_path_factory):
    out, _ = small_data
    db = tmp_path_factory.mktemp("w") / "w.duckdb"
    load_duckdb(out, db)
    return DuckDBEngine(db)


@pytest.fixture
def bank(engine):
    gold = engine.run(SQL)["rows"][0][0]
    return [{"id": f"Q{i:03d}", "question": f"q{i}", "difficulty": "easy", "answer_type": "count",
             "gold_answer": str(gold)} for i in range(1, 4)], gold


def _grid(bank, engine, log, llm, **kw):
    out = []
    res = run_grid(bank=bank, cfg=CFG, llm=llm, engine=engine, log=log, out=out.append,
                   dry_run=kw.pop("dry_run", lambda sql: 12_345_678), **kw)
    return res, out


def test_plan_size_and_order():
    bank = [{"id": f"Q{i:03d}"} for i in range(1, 11)]
    plan = grid_plan(bank, CFG)
    assert len(plan) == 10 * 4 * 2
    first_q = plan[0][0]["id"]
    assert [(lv, r) for q, lv, r in plan[:8]] == [(lv, r) for lv in ("L0", "L1", "L2", "L3") for r in (False, True)]
    assert all(q["id"] == first_q for q, _, _ in plan[:8])  # question-major
    assert [q["id"] for q, *_ in grid_plan(bank, CFG)] == [q["id"] for q, *_ in plan]  # seeded, stable
    assert [q["id"] for q, *_ in grid_plan(bank, CFG, ids=["Q005", "Q002"])][::8] == ["Q005", "Q002"]
    with pytest.raises(ValueError):
        grid_plan(bank, CFG, ids=["Q999"])


def test_full_grid_logs_every_config_with_bytes(bank, engine, tmp_path):
    bank, gold = bank
    log = RunLog(tmp_path / "runs.duckdb")
    res, out = _grid(bank, engine, log, FakeLLM(gold))
    assert res == {"done": 24, "total": 24, "ran": 24, "stopped": "finished"}
    df = log.query("SELECT * FROM runs")
    assert len(df) == 24 and df["correct"].all() and (df["bytes_estimated"] == 12_345_678).all()
    assert df["reasoning"].sum() == 12 and df.loc[df["reasoning"], "thinking_tokens"].min() == 60  # 2 calls x 30
    assert "[24/24]" in out[-2] and "calls left today" in out[-2] and "days left" in out[-2]


def test_resume_skips_logged_and_stops_before_cap(bank, engine, tmp_path):
    bank, gold = bank
    log = RunLog(tmp_path / "runs.duckdb")
    llm = FakeLLM(gold, left=4 * 2 + 3)  # enough for 4 runs (2 calls each) + 3 spare (< min 4)
    res, out = _grid(bank, engine, log, llm)
    assert res["stopped"] == "daily cap" and res["ran"] == 4
    assert len(log.query("SELECT * FROM runs")) == 4
    assert any("resumes where it left off" in line for line in out)
    res2, _ = _grid(bank, engine, log, FakeLLM(gold))  # next day
    assert res2["ran"] == 20 and res2["done"] == 24
    assert len(log.query("SELECT DISTINCT question_id, context_level, reasoning FROM runs")) == 24


@pytest.mark.parametrize("exc", [DailyCapReached, RetryGaveUp])
def test_quota_error_mid_run_logs_no_partial_row(bank, engine, tmp_path, exc):
    bank, gold = bank
    log = RunLog(tmp_path / "runs.duckdb")
    res, _ = _grid(bank, engine, log, FakeLLM(gold, fail_after=5, exc=exc))  # dies inside run 3
    assert res["ran"] == 2 and res["stopped"].startswith("quota")
    assert len(log.query("SELECT * FROM runs")) == 2


def test_max_runs(bank, engine, tmp_path):
    bank, gold = bank
    res, _ = _grid(bank, engine, RunLog(tmp_path / "r.duckdb"), FakeLLM(gold), max_runs=3)
    assert res["ran"] == 3 and res["stopped"] == "max-runs"


def test_dry_run_failure_keeps_run(bank, engine, tmp_path):
    bank, gold = bank
    log = RunLog(tmp_path / "runs.duckdb")

    def boom(sql):
        raise RuntimeError("dry run failed: unrecognized name")
    _grid(bank, engine, log, FakeLLM(gold), dry_run=boom, max_runs=1)
    r = log.query("SELECT * FROM runs").iloc[0]
    assert bool(r["correct"]) and pd.isna(r["bytes_estimated"])
    assert r["dry_run_error"].startswith("RuntimeError: dry run failed")


def test_backfill(bank, engine, tmp_path):
    bank, gold = bank
    log = RunLog(tmp_path / "runs.duckdb")
    _grid(bank, engine, log, FakeLLM(gold), dry_run=None, max_runs=2)
    assert log.query("SELECT COUNT(bytes_estimated) AS n FROM runs")["n"][0] == 0
    assert backfill_bytes(log, lambda sql: 777, out=lambda m: None) == 2
    assert (log.query("SELECT bytes_estimated FROM runs")["bytes_estimated"] == 777).all()
    assert backfill_bytes(log, lambda sql: 777, out=lambda m: None) == 0  # nothing repeats


def test_old_log_gets_new_column(tmp_path):
    p = tmp_path / "old.duckdb"
    with duckdb.connect(str(p)) as c:
        c.execute("CREATE TABLE runs (run_id VARCHAR PRIMARY KEY, question_id VARCHAR)")
        c.execute("INSERT INTO runs VALUES ('a', 'Q001')")
    log = RunLog(p)
    df = log.query("SELECT * FROM runs")
    assert len(df) == 1 and "dry_run_error" in df.columns and "est_cost_usd" in df.columns


def test_days_left():
    assert days_left(450, 2.0, 450) == 2.0
    assert days_left(0, 2.0, 450) == 0


def test_lock(tmp_path):
    p = tmp_path / "grid.lock"
    with GridLock(p):
        assert json.loads(p.read_text())["pid"] == os.getpid()
        with pytest.raises(GridLocked):
            GridLock(p).__enter__()
    assert not p.exists()
    p.write_text(json.dumps({"pid": 999_999_999, "started": "old"}))  # stale
    with GridLock(p):
        assert json.loads(p.read_text())["pid"] == os.getpid()


def test_pid_alive():
    assert pid_alive(os.getpid())
    assert not pid_alive(999_999_999)
    assert not pid_alive(-1)


def test_status_report(bank, engine, tmp_path):
    bank, gold = bank
    log = RunLog(tmp_path / "runs.duckdb")
    _grid(bank, engine, log, FakeLLM(gold), max_runs=8)
    text = status(CFG, log, FakeLLM(gold), bank)
    assert "8/24 runs done, 16 left" in text and "days left" in text
    assert "L0    off       1      1  100.0" in text and "L3    on" in text


def test_save_snapshot_appends(tmp_path):
    import datetime as dt
    from scripts.grid_status import save_snapshot
    p = tmp_path / "docs" / "grid_progress.md"
    save_snapshot("first", p, dt.datetime(2026, 12, 19, 8, 0))
    save_snapshot("second", p, dt.datetime(2026, 12, 20, 8, 0))
    text = p.read_text(encoding="utf-8")
    assert text.count("# Grid progress") == 1 and text.count("estimates") == 1
    assert text.index("## 2026-12-19 08:00") < text.index("first") < text.index("## 2026-12-20 08:00") < text.index("second")
