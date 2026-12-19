"""BigQuery runner with cost guards.

- dry_run(sql): bytes a query would scan (free).
- run(sql): real query. Always sets maximum_bytes_billed from config. Results are cached by
  SQL text, so the same query never runs twice. Every billed query is appended to a ledger;
  a query is refused if it could push this month's billed bytes past monthly_bytes_budget.
- Read-only: anything but a single SELECT / WITH statement is refused. (The full guard for
  agent SQL is agent/sql_guard.py, built in a later phase.)

Unqualified table names resolve to the insurance_fake dataset, so the same SQL text runs
on DuckDB and BigQuery.
"""
from __future__ import annotations

import datetime as dt
import decimal
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from common.config import load_config, resolve

MIN_BILL_PER_TABLE = 10 * 1024 * 1024  # BigQuery bills at least 10 MB per table referenced


class NotReadOnly(ValueError):
    pass


class ScanTooLarge(RuntimeError):
    pass


class BudgetExceeded(RuntimeError):
    pass


def assert_read_only(sql: str) -> None:
    body = re.sub(r"--[^\n]*|/\*.*?\*/", " ", sql, flags=re.S).strip().rstrip(";").strip()
    if ";" in body:
        raise NotReadOnly("multiple statements are not allowed")
    if not re.match(r"(?is)^(select|with)\b", body):
        raise NotReadOnly("only SELECT / WITH queries are allowed")


def sql_key(sql: str) -> str:
    return hashlib.sha256(" ".join(sql.split()).encode()).hexdigest()


def _jsonable(v: Any) -> Any:
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    return v


def _this_month() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")


class BigQueryRunner:
    def __init__(self, cfg: dict | None = None, client=None,
                 cache_dir: Path | None = None, ledger_path: Path | None = None):
        self.cfg = cfg or load_config()
        bq = self.cfg["bigquery"]
        self.project, self.dataset, self.location = bq["project_id"], bq["dataset"], bq["location"]
        if not self.project:
            raise ValueError("bigquery.project_id is empty in config.yaml (or set GOOGLE_CLOUD_PROJECT).")
        self.max_bytes_billed = int(bq["maximum_bytes_billed"])
        self.monthly_budget = int(bq["monthly_bytes_budget"])
        self.cache_dir = cache_dir or resolve(self.cfg["query_cache_dir"])
        self.ledger_path = ledger_path or resolve(bq.get("ledger_path", "logs/bq_billed.jsonl"))
        self._client = client

    @property
    def client(self):
        if self._client is None:
            from google.cloud import bigquery
            self._client = bigquery.Client(project=self.project, location=self.location)
        return self._client

    def _job_config(self, dry: bool):
        from google.cloud import bigquery
        return bigquery.QueryJobConfig(
            dry_run=dry,
            use_query_cache=not dry,
            default_dataset=f"{self.project}.{self.dataset}",
            maximum_bytes_billed=self.max_bytes_billed,
        )

    # ------------------------------------------------------------ cache + ledger
    def _cache_path(self, kind: str, sql: str) -> Path:
        return self.cache_dir / kind / f"{sql_key(sql)}.json"

    def _cache_get(self, kind: str, sql: str) -> dict | None:
        p = self._cache_path(kind, sql)
        return json.loads(p.read_text()) if p.exists() else None

    def _cache_put(self, kind: str, sql: str, value: dict) -> None:
        p = self._cache_path(kind, sql)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value))

    def month_billed(self, month: str | None = None) -> int:
        month = month or _this_month()
        if not self.ledger_path.exists():
            return 0
        total = 0
        for line in self.ledger_path.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                if row["month"] == month:
                    total += int(row["bytes_billed"])
        return total

    def _ledger_add(self, sql: str, job_id: str, bytes_billed: int) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        row = {"month": _this_month(), "at": dt.datetime.now(dt.timezone.utc).isoformat(),
               "sql_key": sql_key(sql), "job_id": job_id, "bytes_billed": int(bytes_billed)}
        with open(self.ledger_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")

    # ------------------------------------------------------------ queries
    def dry_run(self, sql: str) -> int:
        assert_read_only(sql)
        hit = self._cache_get("dry", sql)
        if hit is not None:
            return hit["bytes"]
        job = self.client.query(sql, job_config=self._job_config(dry=True))
        n = int(job.total_bytes_processed or 0)
        self._cache_put("dry", sql, {"bytes": n})
        return n

    def run(self, sql: str, max_scan_bytes: int | None = None) -> dict:
        """Returns {rows, bytes_processed, bytes_billed, cached}. Raises ScanTooLarge if the
        dry run exceeds max_scan_bytes, BudgetExceeded if the month budget could be passed."""
        assert_read_only(sql)
        hit = self._cache_get("run", sql)
        if hit is not None:
            return {**hit, "cached": True}
        est = self.dry_run(sql)
        if max_scan_bytes is not None and est > max_scan_bytes:
            raise ScanTooLarge(f"dry run says {est:,} bytes > limit {max_scan_bytes:,}")
        if est > self.max_bytes_billed:
            raise ScanTooLarge(f"dry run says {est:,} bytes > maximum_bytes_billed {self.max_bytes_billed:,}")
        worst = max(est, MIN_BILL_PER_TABLE)
        if self.month_billed() + worst > self.monthly_budget:
            raise BudgetExceeded(f"month billed {self.month_billed():,} + {worst:,} would pass "
                                 f"budget {self.monthly_budget:,}")
        job = self.client.query(sql, job_config=self._job_config(dry=False))
        rows = [[_jsonable(v) for v in r.values()] for r in job.result()]
        billed = int(job.total_bytes_billed or 0)
        self._ledger_add(sql, job.job_id, billed)
        out = {"rows": rows, "bytes_processed": int(job.total_bytes_processed or 0), "bytes_billed": billed}
        self._cache_put("run", sql, out)
        return {**out, "cached": False}
