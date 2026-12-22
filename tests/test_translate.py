"""DuckDB -> BigQuery translation for dry runs (warehouse/translate.py)."""
import pytest

from warehouse.translate import duckdb_to_bigquery as t


@pytest.mark.parametrize("duck, want", [
    # TIMESTAMP literal stays TIMESTAMP (sqlglot alone writes DATETIME)
    ("SELECT 1 FROM service_calls s WHERE s.call_ts >= TIMESTAMP '2026-01-01 00:00:00'",
     "s.call_ts >= CAST('2026-01-01 00:00:00' AS TIMESTAMP)"),
    ("SELECT CAST(call_ts AS TIMESTAMP) FROM service_calls", "CAST(call_ts AS TIMESTAMP)"),
    # timestamp column vs DATE value
    ("SELECT 1 FROM service_calls WHERE call_ts >= DATE '2026-01-01'",
     "call_ts >= CAST(CAST('2026-01-01' AS DATE) AS TIMESTAMP)"),
    ("SELECT 1 FROM service_calls WHERE DATE '2026-01-01' <= call_ts",
     "CAST(CAST('2026-01-01' AS DATE) AS TIMESTAMP) <= call_ts"),
    ("SELECT 1 FROM service_calls WHERE call_ts BETWEEN DATE '2026-01-01' AND DATE '2026-01-31'",
     "call_ts BETWEEN CAST(CAST('2026-01-01' AS DATE) AS TIMESTAMP) AND CAST(CAST('2026-01-31' AS DATE) AS TIMESTAMP)"),
    # date +/- interval vs a timestamp column
    ("SELECT 1 FROM claims c JOIN service_calls s ON 1=1 WHERE s.call_ts >= c.claim_date - INTERVAL 7 DAY",
     "s.call_ts >= CAST(c.claim_date - INTERVAL '7' DAY AS TIMESTAMP)"),
    # strftime: timestamp column, date column, and DuckDB's (fmt, x) argument order
    ("SELECT strftime(call_ts, '%Y-%m') FROM service_calls", "FORMAT_TIMESTAMP('%Y-%m', call_ts)"),
    ("SELECT strftime(claim_date, '%Y-%m') FROM claims", "FORMAT_DATE('%Y-%m', claim_date)"),
    ("SELECT count(*) FROM policies WHERE strftime('%Y', start_date) = '2025'", "FORMAT_DATE('%Y', start_date)"),
    # date_part, date_trunc on a date, date - date
    ("SELECT date_part('year', claim_date) FROM claims", "EXTRACT(YEAR FROM claim_date)"),
    ("SELECT date_trunc('month', claim_date) FROM claims", "DATE_TRUNC(claim_date, MONTH)"),
    ("SELECT 1 FROM claims c JOIN service_calls s ON 1=1 WHERE date_trunc('month', c.claim_date) = date_trunc('month', s.call_ts)",
     "CAST(DATE_TRUNC(c.claim_date, MONTH) AS TIMESTAMP) = TIMESTAMP_TRUNC(s.call_ts, MONTH)"),
    ("SELECT COUNT(*) FROM claims WHERE report_date - claim_date > 30", "DATE_DIFF(report_date, claim_date, DAY) > 30"),
])
def test_rewrite(duck, want):
    assert want in t(duck)


@pytest.mark.parametrize("duck", [
    "SELECT COUNT(*) FROM claims WHERE claim_date >= DATE '2025-01-01' AND state = 'TX'",
    "SELECT AVG(paid_amount) FROM claims WHERE claim_month BETWEEN 202407 AND 202409",
    "SELECT claim_date - INTERVAL 7 DAY FROM claims",
])
def test_plain_sql_unchanged_from_sqlglot(duck):
    import sqlglot
    assert t(duck) == sqlglot.transpile(duck, read="duckdb", write="bigquery")[0]
