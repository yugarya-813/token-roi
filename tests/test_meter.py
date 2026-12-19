import datetime as dt

import pytest

from common.config import load_config
from meter.log import NAMES, RunLog, estimate_cost, load_prices, model_price


def test_every_configured_gemini_model_has_a_price():
    prices = load_prices()
    for role, name in load_config()["models"].items():
        if role.endswith("ollama"):
            continue
        p = prices["gemini"][name]
        assert p["input_per_1m"] > 0 and p["output_per_1m"] > 0
        assert p["source_url"].startswith("https://") and p["checked_on"] and "confirmed" in p
    bq = prices["bigquery"]
    assert bq["on_demand_per_tib"] > 0 and bq["source_url"].startswith("https://") and "confirmed" in bq


def test_estimate_cost_formula():
    p = {"gemini": {"m": {"input_per_1m": 0.30, "output_per_1m": 2.50}},
         "bigquery": {"on_demand_per_tib": 6.25}}
    got = estimate_cost("m", 1_000_000, 100_000, 50_000, bytes_billed=1024 ** 4, prices=p)
    assert got == pytest.approx(0.30 + 0.15 * 2.50 + 6.25)
    assert estimate_cost("m", 0, 0, 0, prices=p) == 0


def test_price_change_by_date():
    p = {"gemini": {"m": {"input_per_1m": 1, "output_per_1m": 2,
                          "price_changes": [{"effective": "2027-01-01", "input_per_1m": 3, "output_per_1m": 4}]}}}
    assert model_price("m", dt.date(2026, 12, 31), p) == (1, 2)
    assert model_price("m", dt.date(2027, 1, 1), p) == (3, 4)


def test_unknown_model_price():
    with pytest.raises(KeyError):
        estimate_cost("no-such-model", 1, 1, 0)


def _row(**kw):
    r = {n: None for n in NAMES}
    r.update(run_id="r1", question_id="Q001", difficulty="easy", context_level="L0", reasoning=False,
             model="m", input_tokens=10, output_tokens=2, thinking_tokens=0, llm_calls=2, sql_retries=0,
             bytes_billed=0, latency_ms=5, est_cost_usd=0.1, correct=True,
             created_at=dt.datetime(2026, 12, 18), target="duckdb", prompt_version="p1", llm_cached=False)
    r.update(kw)
    return r


def test_runlog_append_exists_and_columns(tmp_path):
    log = RunLog(tmp_path / "runs.duckdb")
    assert not log.exists("Q001", "L0", False, "m", "duckdb", "p1")
    log.append(_row())
    assert log.exists("Q001", "L0", False, "m", "duckdb", "p1")
    assert not log.exists("Q001", "L3", False, "m", "duckdb", "p1")
    df = log.query("SELECT * FROM runs")
    assert list(df.columns) == NAMES and len(df) == 1
    with pytest.raises(ValueError):
        log.append({"run_id": "x"})


def test_log_has_claude_md_columns():
    required = ("run_id question_id difficulty context_level reasoning model input_tokens output_tokens "
                "thinking_tokens llm_calls sql_retries bytes_estimated bytes_billed latency_ms est_cost_usd "
                "correct error created_at").split()
    assert NAMES[:len(required)] == required
