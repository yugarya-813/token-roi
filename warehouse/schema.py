"""Single source of truth for warehouse table schemas.

Used by data/generate.py (parquet schema), warehouse/load.py (DuckDB + BigQuery).
Each column: (name, kind, nullable). Kinds map to pyarrow / BigQuery types below.
"""
from __future__ import annotations

import pyarrow as pa

INT, STR, DATE, TS, MONEY, FLOAT, BOOL = "int", "str", "date", "ts", "money", "float", "bool"

TABLES: dict[str, list[tuple[str, str, bool]]] = {
    "members": [
        ("member_id", INT, False),
        ("first_name", STR, False),
        ("last_name", STR, False),
        ("birth_date", DATE, False),
        ("gender", STR, False),
        ("state", STR, False),
        ("zip", STR, False),
        ("join_date", DATE, False),
        ("segment", STR, False),
        ("is_test_account", BOOL, False),
    ],
    "policies": [
        ("policy_id", INT, False),
        ("member_id", INT, False),
        ("product", STR, False),
        ("state", STR, False),
        ("start_date", DATE, False),
        ("end_date", DATE, True),
        ("status", STR, False),
        ("annual_premium", MONEY, False),
    ],
    "claims": [
        ("claim_id", INT, False),
        ("policy_id", INT, False),
        ("member_id", INT, False),
        ("product", STR, False),
        ("state", STR, False),
        ("claim_date", DATE, False),
        ("claim_month", INT, False),   # YYYYMM of claim_date, e.g. 202407; partition column
        ("report_date", DATE, False),
        ("cause", STR, False),
        ("status", STR, False),
        ("claimed_amount", MONEY, False),
        ("paid_amount", MONEY, False),
        ("adjuster_id", INT, False),
        ("is_duplicate", BOOL, False),
    ],
    "payments": [
        ("payment_id", INT, False),
        ("claim_id", INT, False),
        ("payment_date", DATE, False),
        ("amount", MONEY, False),
        ("payment_type", STR, False),
        ("is_reversed", BOOL, False),
    ],
    "service_calls": [
        ("call_id", INT, False),
        ("member_id", INT, False),
        ("call_ts", TS, False),
        ("channel", STR, False),
        ("reason", STR, False),
        ("duration_sec", INT, False),
        ("resolved", BOOL, False),
        ("csat", INT, True),
    ],
}

# BigQuery physical layout (claims is the big one).
# Integer-range partitioning on YYYYMM, not DATE partitioning: the BigQuery sandbox forces a
# 60-day partition expiration on time-unit partitions, which would drop old claims. Range
# partitions are not affected. Range bounds come from the data date range (see month_range).
PARTITION = {"claims": "claim_month"}
CLUSTER = {"claims": ["state"]}


def yyyymm(date_str: str) -> int:
    """'2024-07-15' -> 202407."""
    return int(date_str[:4]) * 100 + int(date_str[5:7])


def month_range(start_date: str, end_date: str) -> tuple[int, int]:
    """(start, end_exclusive) integer partition bounds covering the date range, interval 1.
    YYYYMM values like 202413 never occur; those partitions simply stay empty."""
    return yyyymm(start_date), yyyymm(end_date) + 1

_ARROW = {
    INT: pa.int64(),
    STR: pa.string(),
    DATE: pa.date32(),
    TS: pa.timestamp("us"),
    MONEY: pa.float64(),
    FLOAT: pa.float64(),
    BOOL: pa.bool_(),
}
_BQ = {INT: "INT64", STR: "STRING", DATE: "DATE", TS: "TIMESTAMP", MONEY: "FLOAT64", FLOAT: "FLOAT64", BOOL: "BOOL"}


def arrow_schema(table: str) -> pa.Schema:
    return pa.schema([pa.field(n, _ARROW[k], nullable=nl) for n, k, nl in TABLES[table]])


def bq_columns(table: str) -> list[tuple[str, str, str]]:
    """(name, BigQuery type, mode) per column."""
    return [(n, _BQ[k], "NULLABLE" if nl else "REQUIRED") for n, k, nl in TABLES[table]]
