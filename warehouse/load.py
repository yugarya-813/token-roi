"""Load the generated parquet files into the warehouse.

    python warehouse/load.py                   # auto: BigQuery if bigquery.project_id is set, else DuckDB
    python warehouse/load.py --target duckdb
    python warehouse/load.py --target bigquery

BigQuery uses load jobs from local parquet (free, works in the sandbox; no DML, no queries).
Row counts are checked against data/out/manifest.json using table metadata (free).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.config import load_config, resolve  # noqa: E402
from warehouse.schema import CLUSTER, PARTITION, TABLES, bq_columns, month_range  # noqa: E402


class RowCountMismatch(RuntimeError):
    pass


def choose_target(cfg: dict, target: str = "auto") -> str:
    if target != "auto":
        return target
    return "bigquery" if cfg["bigquery"].get("project_id") else "duckdb"


def read_manifest(data_dir: Path) -> dict:
    path = data_dir / "manifest.json"
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run: python data/generate.py")
    return json.loads(path.read_text())


def _check(table: str, expected: int, got: int, hint: str = "") -> None:
    if expected != got:
        raise RowCountMismatch(f"{table}: expected {expected:,} rows, warehouse has {got:,}. {hint}")


def load_duckdb(data_dir: Path, db_path: Path) -> dict[str, int]:
    import duckdb

    manifest = read_manifest(data_dir)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    with duckdb.connect(str(db_path)) as con:
        for t in TABLES:
            src = (data_dir / f"{t}.parquet").as_posix()
            con.execute(f"CREATE OR REPLACE TABLE {t} AS SELECT * FROM read_parquet('{src}')")
            counts[t] = con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            _check(t, manifest["tables"][t]["rows"], counts[t])
            print(f"  {t:<14} {counts[t]:>10,} rows", flush=True)
    return counts


def bq_job_config(table: str, months: tuple[int, int]):
    """months = (start, end_exclusive) YYYYMM bounds for integer-range partitioning."""
    from google.cloud import bigquery

    cfg = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.PARQUET,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        schema=[bigquery.SchemaField(n, typ, mode=mode) for n, typ, mode in bq_columns(table)],
    )
    if table in PARTITION:
        cfg.range_partitioning = bigquery.RangePartitioning(
            field=PARTITION[table],
            range_=bigquery.PartitionRange(start=months[0], end=months[1], interval=1))
    if table in CLUSTER:
        cfg.clustering_fields = CLUSTER[table]
    return cfg


def load_bigquery(data_dir: Path, cfg: dict, client=None) -> dict[str, int]:
    from google.cloud import bigquery

    bq = cfg["bigquery"]
    project, dataset, location = bq["project_id"], bq["dataset"], bq["location"]
    if not project:
        raise ValueError("bigquery.project_id is empty in config.yaml (or set GOOGLE_CLOUD_PROJECT).")
    manifest = read_manifest(data_dir)
    client = client or bigquery.Client(project=project, location=location)  # ADC credentials

    ds = bigquery.Dataset(f"{project}.{dataset}")
    ds.location = location
    client.create_dataset(ds, exists_ok=True)

    months = month_range(manifest["start_date"], manifest["end_date"])
    counts = {}
    for t in TABLES:
        table_id = f"{project}.{dataset}.{t}"
        with open(data_dir / f"{t}.parquet", "rb") as f:
            job = client.load_table_from_file(f, table_id, job_config=bq_job_config(t, months))
        job.result()
        meta = client.get_table(table_id)
        counts[t] = meta.num_rows
        print(f"  {t:<14} {meta.num_rows:>10,} rows  {(meta.num_bytes or 0) / 1e6:8.1f} MB in BigQuery",
              flush=True)
        hint = (f"Check that every {PARTITION[t]} value is inside the partition range {months} "
                "and that no partition expiration is set.") if t in PARTITION else ""
        _check(t, manifest["tables"][t]["rows"], counts[t], hint)
    return counts


def main() -> None:
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--target", choices=["auto", "duckdb", "bigquery"], default="auto")
    ap.add_argument("--data", default=cfg["data"]["out_dir"])
    a = ap.parse_args()
    data_dir = resolve(a.data)
    target = choose_target(cfg, a.target)
    t0 = time.perf_counter()
    if target == "duckdb":
        db = resolve(cfg["warehouse"]["duckdb_path"])
        print(f"Loading {data_dir} -> DuckDB {db}")
        load_duckdb(data_dir, db)
    else:
        print(f"Loading {data_dir} -> BigQuery {cfg['bigquery']['project_id']}.{cfg['bigquery']['dataset']}")
        load_bigquery(data_dir, cfg)
    print(f"Done in {time.perf_counter() - t0:.0f}s. All row counts match manifest.")


if __name__ == "__main__":
    main()
