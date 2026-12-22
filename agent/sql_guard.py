"""Read-only guard for model-written SQL.

check(sql, dialect) returns the SQL (trailing semicolon removed) or raises SqlRejected.
Accepts only one SELECT / WITH / UNION query over the warehouse tables (and its own CTEs).
Rejects: DML, DDL, multiple statements, PRAGMA/SET/ATTACH/COPY/INSTALL/DESCRIBE,
file and table functions (read_csv, glob, query, ...), string or unknown table names, and SQL longer than
MAX_SQL_CHARS (a cheap guard against a runaway reply; the longest logged agent SQL is under 1,000 characters).
DuckDB also runs read-only with external access off, as a second layer.
"""
from __future__ import annotations

import sqlglot
from sqlglot import exp

from warehouse.schema import TABLES

ALLOWED_TABLES = frozenset(TABLES)
ALLOWED_DATASETS = {"", "insurance_fake"}
MAX_SQL_CHARS = 20_000

_FORBIDDEN_NODES = tuple(getattr(exp, n) for n in (
    "Insert", "Update", "Delete", "Drop", "Create", "Merge", "Alter", "TruncateTable", "Command",
    "Pragma", "Set", "Copy", "Attach", "Detach", "Install", "Describe", "Use", "Transaction",
    "Commit", "Rollback", "Grant", "Revoke", "Export", "Load", "LoadData", "Into",
) if hasattr(exp, n))

_FORBIDDEN_FUNCS = {
    "glob", "query", "query_table", "getenv", "current_setting", "sniff_csv", "parquet_scan",
    "parquet_metadata", "parquet_schema", "external_query", "load_file", "http_get", "http_post",
    "sqlite_scan", "postgres_scan", "mysql_scan", "iceberg_scan", "delta_scan", "json_execute_serialized_sql",
}
_FORBIDDEN_PREFIXES = ("read_", "duckdb_", "pg_", "pragma_", "sqlite_", "postgres_", "mysql_")
_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)


class SqlRejected(ValueError):
    pass


def _func_name(f: exp.Func) -> str:
    if isinstance(f, exp.Anonymous):
        return str(f.name).lower()
    return f.sql_name().lower()


def check(sql: str, dialect: str = "duckdb") -> str:
    if not sql or not sql.strip():
        raise SqlRejected("empty SQL")
    if len(sql) > MAX_SQL_CHARS:
        raise SqlRejected(f"SQL too long: {len(sql):,} characters > {MAX_SQL_CHARS:,}")
    try:
        parsed = [e for e in sqlglot.parse(sql, read=dialect) if e is not None]
    except sqlglot.errors.ParseError as e:
        raise SqlRejected(f"could not parse SQL: {str(e).splitlines()[0][:200]}") from e
    if len(parsed) != 1:
        raise SqlRejected(f"exactly one statement allowed, got {len(parsed)}")
    root = parsed[0]
    if not isinstance(root, _ROOTS):
        raise SqlRejected(f"only SELECT queries are allowed, got {root.key.upper()}")

    for node in root.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise SqlRejected(f"forbidden statement: {node.key.upper()}")
        if isinstance(node, exp.Func):
            name = _func_name(node)
            if name in _FORBIDDEN_FUNCS or name.startswith(_FORBIDDEN_PREFIXES):
                raise SqlRejected(f"forbidden function: {name}")

    ctes = {c.alias_or_name.lower() for c in root.find_all(exp.CTE)}
    for t in root.find_all(exp.Table):
        if not isinstance(t.this, exp.Identifier):
            raise SqlRejected("table functions are not allowed in FROM")
        name = t.name.lower()
        if t.catalog or t.db.lower() not in ALLOWED_DATASETS:
            raise SqlRejected(f"table {t.sql()} is outside the warehouse")
        if name not in ALLOWED_TABLES and name not in ctes:
            raise SqlRejected(f"unknown table: {t.name}")
    return sql.strip().rstrip(";").strip()
