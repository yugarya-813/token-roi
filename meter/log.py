"""Run log: one row per run in logs/runs.duckdb, plus the cost ESTIMATE.

Columns: the log row from CLAUDE.md, then target, sql, answer, gold_answer, prompt_version,
llm_cached, dry_run_error. Columns added later are added to an existing log on open. Dollar figures are estimates: tokens x public paid price (meter/prices.yaml)
+ BigQuery bytes billed x on-demand price. We run on free tiers; nothing is billed.
"""
from __future__ import annotations

import datetime as dt
from functools import lru_cache
from pathlib import Path

import duckdb
import yaml

from common.config import resolve

COLUMNS = [
    ("run_id", "VARCHAR PRIMARY KEY"), ("question_id", "VARCHAR"), ("difficulty", "VARCHAR"),
    ("context_level", "VARCHAR"), ("reasoning", "BOOLEAN"), ("model", "VARCHAR"),
    ("input_tokens", "BIGINT"), ("output_tokens", "BIGINT"), ("thinking_tokens", "BIGINT"),
    ("llm_calls", "INTEGER"), ("sql_retries", "INTEGER"), ("bytes_estimated", "BIGINT"),
    ("bytes_billed", "BIGINT"), ("latency_ms", "BIGINT"), ("est_cost_usd", "DOUBLE"),
    ("correct", "BOOLEAN"), ("error", "VARCHAR"), ("created_at", "TIMESTAMP"),
    # extra columns
    ("target", "VARCHAR"), ("sql", "VARCHAR"), ("answer", "VARCHAR"), ("gold_answer", "VARCHAR"),
    ("prompt_version", "VARCHAR"), ("llm_cached", "BOOLEAN"), ("dry_run_error", "VARCHAR"),
]
NAMES = [n for n, _ in COLUMNS]
TIB = 1024 ** 4


@lru_cache(maxsize=1)
def load_prices(path: str | None = None) -> dict:
    return yaml.safe_load(Path(path or resolve("meter/prices.yaml")).read_text(encoding="utf-8"))


def model_price(model: str, on: dt.date, prices: dict | None = None) -> tuple[float, float]:
    """(input_per_1m, output_per_1m) effective on date `on`."""
    prices = prices or load_prices()
    if model not in prices["gemini"]:
        raise KeyError(f"no price for model {model!r} in meter/prices.yaml")
    p = prices["gemini"][model]
    inp, out = p["input_per_1m"], p["output_per_1m"]
    for ch in sorted(p.get("price_changes", []), key=lambda c: c["effective"]):
        if on >= dt.date.fromisoformat(ch["effective"]):
            inp, out = ch["input_per_1m"], ch["output_per_1m"]
    return inp, out


def estimate_cost(model: str, input_tokens: int, output_tokens: int, thinking_tokens: int,
                  bytes_billed: int = 0, on: dt.date | None = None, prices: dict | None = None) -> float:
    """ESTIMATE in USD. Thinking tokens are priced as output (per prices.yaml)."""
    prices = prices or load_prices()
    inp, out = model_price(model, on or dt.date.today(), prices)
    llm = (input_tokens * inp + (output_tokens + thinking_tokens) * out) / 1_000_000
    bq = (bytes_billed or 0) / TIB * prices["bigquery"]["on_demand_per_tib"]
    return round(llm + bq, 8)


class RunLog:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or resolve("logs/runs.duckdb"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._con() as c:
            c.execute(f"CREATE TABLE IF NOT EXISTS runs ({', '.join(f'{n} {t}' for n, t in COLUMNS)})")
            have = {r[0] for r in c.execute("SELECT column_name FROM information_schema.columns "
                                            "WHERE table_name = 'runs'").fetchall()}
            for n, t in COLUMNS:
                if n not in have:
                    c.execute(f"ALTER TABLE runs ADD COLUMN {n} {t.replace(' PRIMARY KEY', '')}")

    def _con(self):
        return duckdb.connect(str(self.path))

    def append(self, row: dict) -> None:
        missing = set(NAMES) - set(row)
        extra = set(row) - set(NAMES)
        if missing or extra:
            raise ValueError(f"log row columns wrong: missing {sorted(missing)}, extra {sorted(extra)}")
        with self._con() as c:
            c.execute(f"INSERT INTO runs ({', '.join(NAMES)}) VALUES ({', '.join('?' * len(NAMES))})",
                      [row[n] for n in NAMES])

    def exists(self, question_id: str, context_level: str, reasoning: bool, model: str, target: str,
               prompt_version: str) -> bool:
        with self._con() as c:
            return c.execute(
                """SELECT COUNT(*) FROM runs WHERE question_id = ? AND context_level = ? AND reasoning = ?
                   AND model = ? AND target = ? AND prompt_version = ?""",
                [question_id, context_level, reasoning, model, target, prompt_version]).fetchone()[0] > 0

    def update_bytes(self, run_id: str, bytes_estimated: int | None, dry_run_error: str | None) -> None:
        with self._con() as c:
            c.execute("UPDATE runs SET bytes_estimated = ?, dry_run_error = ? WHERE run_id = ?",
                      [bytes_estimated, dry_run_error, run_id])

    def query(self, sql: str, params: list | None = None):
        with self._con() as c:
            return c.execute(sql, params or []).fetchdf()
