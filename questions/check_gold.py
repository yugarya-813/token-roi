"""Check every gold query in questions/bank.csv on DuckDB and BigQuery, and fill gold_answer.

    python questions/check_gold.py               # DuckDB + BigQuery (dry run; real run if small)
    python questions/check_gold.py --no-bigquery

For each question with SQL:
1. Run gold_sql on local DuckDB -> gold answer (written to bank.csv gold_answer).
2. Run naive_sql on DuckDB -> shows how far the trap-ignoring answer is from gold.
3. BigQuery dry run (free) -> bytes the query would scan.
4. If the dry run is under gold_real_run_max_bytes, run it on BigQuery for real (capped by
   maximum_bytes_billed, cached by SQL text) and compare to DuckDB with the grading rule.
Writes questions/gold_check.csv.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.config import load_config, resolve  # noqa: E402
from questions.grade import format_gold, grade, parse_gold  # noqa: E402

BANK = resolve("questions/bank.csv")
REPORT = resolve("questions/gold_check.csv")


def read_bank(path: Path = BANK) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_bank(rows: list[dict], path: Path = BANK) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def extract(rows: list[list], answer_type: str):
    """Query result rows -> answer value for the given type."""
    if answer_type == "list":
        return [r[0] for r in rows]
    if len(rows) != 1 or len(rows[0]) != 1:
        raise ValueError(f"{answer_type} query must return one value, got {len(rows)} rows")
    return rows[0][0]


def rel_diff(a, b) -> float | None:
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return None
    return abs(a - b) / abs(b) if b else (0.0 if a == b else float("inf"))


def main() -> int:
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--no-bigquery", action="store_true")
    ap.add_argument("--bank", default=str(BANK), help="question bank CSV (default questions/bank.csv)")
    ap.add_argument("--report", default=str(REPORT), help="report CSV (default questions/gold_check.csv)")
    a = ap.parse_args()
    bank_path, report_path = Path(a.bank), Path(a.report)
    rel_tol = cfg["grading"]["rel_tol"]
    gate = int(cfg["gold_real_run_max_bytes"])

    import duckdb
    con = duckdb.connect(str(resolve(cfg["warehouse"]["duckdb_path"])), read_only=True)
    bq = None
    if not a.no_bigquery:
        from warehouse.bq import BigQueryRunner
        bq = BigQueryRunner(cfg)

    bank = read_bank(bank_path)
    report, problems = [], 0
    for q in bank:
        r = {"id": q["id"], "answer_type": q["answer_type"], "gold_answer": "", "naive_answer": "",
             "trap_changes_answer": "", "naive_rel_diff": "", "bq_dry_run_bytes": "",
             "bq_bytes_billed": "", "bq_ran": "", "bq_answer": "", "duckdb_bq_agree": ""}
        t = q["answer_type"]
        if t == "cannot_answer":
            q["gold_answer"] = ""
            r["gold_answer"] = "(cannot answer)"
            if q["naive_sql"].strip():
                naive = extract(con.execute(q["naive_sql"]).fetchall(), "count")
                r["naive_answer"] = naive
                r["trap_changes_answer"] = "yes"  # any number is wrong here
            report.append(r)
            continue

        gold = extract(con.execute(q["gold_sql"]).fetchall(), t)
        q["gold_answer"] = format_gold(gold, t)
        gold = parse_gold(q["gold_answer"], t)
        r["gold_answer"] = q["gold_answer"]
        if q["naive_sql"].strip():
            naive = extract(con.execute(q["naive_sql"]).fetchall(), t)
            r["naive_answer"] = format_gold(naive, t)
            r["trap_changes_answer"] = "no" if grade(naive, gold, t, rel_tol) else "yes"
            d = rel_diff(naive, gold) if t != "list" else None
            r["naive_rel_diff"] = "" if d is None else f"{d:.4%}"

        if bq is not None:
            dry = bq.dry_run(q["gold_sql"])
            r["bq_dry_run_bytes"] = dry
            if dry < gate:
                res = bq.run(q["gold_sql"], max_scan_bytes=gate)
                bq_val = extract(res["rows"], t)
                r["bq_ran"] = "cached" if res["cached"] else "yes"
                r["bq_bytes_billed"] = res["bytes_billed"]
                r["bq_answer"] = format_gold(bq_val, t)
                ok = grade(bq_val, gold, t, rel_tol)
                r["duckdb_bq_agree"] = "yes" if ok else "NO"
                problems += not ok
            else:
                r["bq_ran"] = "no (dry run over limit)"
        report.append(r)
        print(f"{q['id']}  {t:<8} gold={r['gold_answer']:<28} naive={r['naive_answer']:<28} "
              f"dry={r['bq_dry_run_bytes'] or '-':>11} agree={r['duckdb_bq_agree'] or '-'}", flush=True)

    write_bank(bank, bank_path)
    with open(report_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(report[0]))
        w.writeheader()
        w.writerows(report)
    if bq is not None:
        print(f"BigQuery billed this month (ledger): {bq.month_billed() / 1e6:.1f} MB")
    print(f"Wrote {bank_path.name} gold answers and {report_path.name}. DuckDB/BigQuery disagreements: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
