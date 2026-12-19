import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from warehouse.bq import (BigQueryRunner, BudgetExceeded, NotReadOnly, ScanTooLarge,
                          assert_read_only, sql_key)

SQL = "SELECT COUNT(*) FROM claims WHERE claim_month = 202503"


def _cfg(budget=800_000_000_000):
    return {"bigquery": {"project_id": "p", "dataset": "insurance_fake", "location": "US",
                         "maximum_bytes_billed": 2_000_000_000, "monthly_bytes_budget": budget},
            "query_cache_dir": "unused"}


class Row(dict):
    pass


def _client(dry_bytes=5_000_000, billed=10_485_760):
    client = MagicMock()

    def query(sql, job_config):
        if job_config.dry_run:
            return SimpleNamespace(total_bytes_processed=dry_bytes)
        return SimpleNamespace(result=lambda: [Row(n=42)], total_bytes_processed=dry_bytes,
                               total_bytes_billed=billed, job_id="job1")
    client.query.side_effect = query
    return client


@pytest.fixture
def runner(tmp_path):
    def make(client, budget=800_000_000_000):
        return BigQueryRunner(_cfg(budget), client=client, cache_dir=tmp_path / "cache",
                              ledger_path=tmp_path / "ledger.jsonl")
    return make


def _real_configs(client):
    return [c.kwargs["job_config"] for c in client.query.call_args_list if not c.kwargs["job_config"].dry_run]


@pytest.mark.parametrize("sql", ["DELETE FROM claims", "SELECT 1; DROP TABLE claims",
                                 "DROP TABLE claims", "UPDATE claims SET paid_amount = 0",
                                 "-- hi\nINSERT INTO claims VALUES (1)"])
def test_rejects_non_select(sql):
    with pytest.raises(NotReadOnly):
        assert_read_only(sql)


def test_accepts_select_and_with():
    assert_read_only(SQL)
    assert_read_only("-- comment\nWITH t AS (SELECT 1 AS x) SELECT x FROM t;")


def test_run_sets_caps_and_default_dataset(runner):
    client = _client()
    out = runner(client).run(SQL)
    assert out == {"rows": [[42]], "bytes_processed": 5_000_000, "bytes_billed": 10_485_760, "cached": False}
    jc = _real_configs(client)[0]
    assert jc.maximum_bytes_billed == 2_000_000_000
    assert jc.default_dataset.dataset_id == "insurance_fake" and jc.default_dataset.project == "p"


def test_dry_run_also_capped_and_cached(runner):
    client = _client()
    r = runner(client)
    assert r.dry_run(SQL) == 5_000_000
    assert r.dry_run(SQL) == 5_000_000
    assert client.query.call_count == 1
    assert client.query.call_args.kwargs["job_config"].maximum_bytes_billed == 2_000_000_000


def test_cached_query_never_runs_twice(runner):
    client = _client()
    r = runner(client)
    r.run(SQL)
    n = client.query.call_count
    again = r.run("  " + SQL.replace(" ", "  ") + "\n")  # same SQL, different whitespace
    assert again["cached"] is True and again["rows"] == [[42]]
    assert client.query.call_count == n
    assert len(_real_configs(client)) == 1


def test_scan_gate(runner):
    client = _client(dry_bytes=150_000_000)
    with pytest.raises(ScanTooLarge):
        runner(client).run(SQL, max_scan_bytes=100_000_000)
    assert _real_configs(client) == []


def test_ledger_and_monthly_budget(runner, tmp_path):
    client = _client()
    r = runner(client, budget=25_000_000)
    r.run(SQL)
    r.run(SQL + " AND state = 'TX'")
    assert r.month_billed() == 2 * 10_485_760
    lines = [json.loads(x) for x in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert [x["sql_key"] for x in lines] == [sql_key(SQL), sql_key(SQL + " AND state = 'TX'")]
    with pytest.raises(BudgetExceeded):  # 20.97 MB + at least 10 MB would pass 25 MB
        r.run(SQL + " AND state = 'CA'")
    assert len(_real_configs(client)) == 2


def test_needs_project(tmp_path):
    cfg = _cfg()
    cfg["bigquery"]["project_id"] = ""
    with pytest.raises(ValueError, match="project_id"):
        BigQueryRunner(cfg, client=MagicMock())
