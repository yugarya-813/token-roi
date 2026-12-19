import json
import shutil
from types import SimpleNamespace
from unittest.mock import MagicMock

import duckdb
import pytest

from common import config as config_mod
from common.config import load_config
from warehouse.load import LayoutChanged, MissingPartitions, RowCountMismatch, bq_job_config, choose_target, load_bigquery, load_duckdb
from warehouse.schema import CLUSTER, PARTITION, TABLES, expected_months, month_range, yyyymm


def _cfg(project=""):
    return {"bigquery": {"project_id": project, "dataset": "insurance_fake", "location": "US"}}


def test_choose_target():
    assert choose_target(_cfg("")) == "duckdb"
    assert choose_target(_cfg("my-proj")) == "bigquery"
    assert choose_target(_cfg(""), "bigquery") == "bigquery"
    assert choose_target(_cfg("my-proj"), "duckdb") == "duckdb"


def test_env_overrides_project(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "env-proj")
    config_mod.load_config.cache_clear()
    try:
        assert load_config()["bigquery"]["project_id"] == "env-proj"
    finally:
        config_mod.load_config.cache_clear()


def test_config_query_limits():
    bq = load_config()["bigquery"]
    assert bq["maximum_bytes_billed"] == 2_000_000_000
    assert bq["monthly_bytes_budget"] == 800_000_000_000


def test_load_duckdb_and_query(small_data, tmp_path):
    out, manifest = small_data
    db = tmp_path / "w.duckdb"
    counts = load_duckdb(out, db)
    assert counts == {t: manifest["tables"][t]["rows"] for t in TABLES}
    with duckdb.connect(str(db), read_only=True) as c:
        avg, n = c.execute("""
            SELECT avg(c.paid_amount), count(*) FROM claims c JOIN members m USING (member_id)
            WHERE c.state = 'TX' AND c.product = 'auto' AND c.status = 'paid'
              AND NOT c.is_duplicate AND NOT m.is_test_account
              AND c.claim_date BETWEEN '2026-07-01' AND '2026-09-30'""").fetchone()
    assert n > 0 and 500 < avg < 20000


def test_load_duckdb_detects_row_mismatch(small_data, tmp_path):
    out, manifest = small_data
    bad = tmp_path / "data"
    shutil.copytree(out, bad)
    m = json.loads((bad / "manifest.json").read_text())
    m["tables"]["claims"]["rows"] += 1
    (bad / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(RowCountMismatch):
        load_duckdb(bad, tmp_path / "w.duckdb")


def test_missing_manifest_message(tmp_path):
    with pytest.raises(FileNotFoundError, match="data/generate.py"):
        load_duckdb(tmp_path, tmp_path / "w.duckdb")


def test_month_range():
    assert yyyymm("2024-07-15") == 202407
    assert month_range("2024-01-01", "2026-11-30") == (202401, 202612)
    assert month_range("2024-01-01", "2026-12-31") == (202401, 202613)  # end is exclusive


def test_bq_job_config_layout():
    c = bq_job_config("claims", (202401, 202612))
    rp = c.range_partitioning
    assert rp.field == "claim_month"
    assert (rp.range_.start, rp.range_.end, rp.range_.interval) == (202401, 202612, 1)
    assert c.time_partitioning is None  # time-unit partitions would hit sandbox 60-day expiration
    assert c.clustering_fields == ["state"]
    assert [f.name for f in c.schema] == [n for n, *_ in TABLES["claims"]]
    assert c.write_disposition == "WRITE_TRUNCATE"
    p = bq_job_config("payments", (202401, 202612))
    assert p.range_partitioning.field == "payment_month" and p.clustering_fields == ["claim_id"]
    assert p.time_partitioning is None
    m = bq_job_config("members", (202401, 202612))
    assert m.range_partitioning is None and m.time_partitioning is None and m.clustering_fields is None


def _mock_client(manifest, off_by=0, drop_month=None, old_layout=False):
    client = MagicMock()
    months = [str(m) for m in expected_months(manifest["start_date"], manifest["end_date"])]
    client.list_partitions.side_effect = lambda tid: [m for m in months if m != drop_month]
    rows = {f"p.insurance_fake.{t}": v["rows"] for t, v in manifest["tables"].items()}
    def get_table(tid):
        t = tid.rsplit(".", 1)[1]
        part = None if old_layout and t == "payments" else PARTITION.get(t)
        return SimpleNamespace(
            num_rows=rows[tid] - (off_by if t == "claims" else 0), num_bytes=1000,
            range_partitioning=SimpleNamespace(field=part) if part else None,
            clustering_fields=None if old_layout and t == "payments" else CLUSTER.get(t))
    client.get_table.side_effect = get_table
    return client


def test_load_bigquery_with_mock(small_data):
    out, manifest = small_data
    client = _mock_client(manifest)
    counts = load_bigquery(out, _cfg("p"), client=client)
    assert counts == {t: manifest["tables"][t]["rows"] for t in TABLES}
    client.create_dataset.assert_called_once()
    assert client.create_dataset.call_args.kwargs == {"exists_ok": True}
    calls = client.load_table_from_file.call_args_list
    assert [c.args[1] for c in calls] == [f"p.insurance_fake.{t}" for t in TABLES]
    claims_cfg = calls[list(TABLES).index("claims")].kwargs["job_config"]
    r = claims_cfg.range_partitioning.range_
    assert (r.start, r.end) == month_range(manifest["start_date"], manifest["end_date"])
    client.query.assert_not_called()  # loading must never spend query bytes
    assert [c.args[0] for c in client.list_partitions.call_args_list] == \
        ["p.insurance_fake.claims", "p.insurance_fake.payments"]


def test_load_bigquery_flags_missing_partition(small_data):
    out, manifest = small_data
    with pytest.raises(MissingPartitions, match="202405"):
        load_bigquery(out, _cfg("p"), client=_mock_client(manifest, drop_month="202405"))


def test_load_bigquery_refuses_layout_change(small_data):
    out, manifest = small_data
    client = _mock_client(manifest, old_layout=True)
    with pytest.raises(LayoutChanged, match="bq rm -f -t p:insurance_fake.payments"):
        load_bigquery(out, _cfg("p"), client=client)
    loaded = [c.args[1] for c in client.load_table_from_file.call_args_list]
    assert "p.insurance_fake.payments" not in loaded
    client.delete_table.assert_not_called()  # the loader never deletes


def test_expected_months():
    ms = expected_months("2024-01-01", "2026-11-30")
    assert len(ms) == 35 and ms[0] == 202401 and ms[11] == 202412 and ms[12] == 202501 and ms[-1] == 202611


def test_load_bigquery_flags_dropped_partitions(small_data):
    out, manifest = small_data
    with pytest.raises(RowCountMismatch, match="partition"):
        load_bigquery(out, _cfg("p"), client=_mock_client(manifest, off_by=5))


def test_load_bigquery_needs_project(small_data):
    out, _ = small_data
    with pytest.raises(ValueError, match="project_id"):
        load_bigquery(out, _cfg(""), client=MagicMock())
