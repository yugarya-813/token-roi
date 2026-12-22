"""DuckDB SQL -> BigQuery SQL for free dry runs (scan estimates).

sqlglot does most of the work; this module fixes the cases where its output does not type-check on our
warehouse (found in the logged runs whose dry run failed):
- DuckDB TIMESTAMP is time-zone naive, so sqlglot writes BigQuery DATETIME. Our only time column type is
  BigQuery TIMESTAMP (`warehouse/schema.py`, kind "ts"), and the warehouse has no DATETIME columns, so
  every TIMESTAMP type and literal is kept as TIMESTAMP.
- A TIMESTAMP column compared with a DATE value: the DATE side is cast to TIMESTAMP.
- strftime(<timestamp column>, fmt) -> FORMAT_TIMESTAMP(fmt, col) (sqlglot writes FORMAT_DATE); DuckDB also
  accepts strftime(fmt, x), which sqlglot reads the wrong way round, so the arguments are swapped back.
- date_part('unit', x) -> EXTRACT(UNIT FROM x).
- date_trunc on a DATE column stays a DATE (DATE_TRUNC), not TIMESTAMP_TRUNC.
- date - date is a number of days in DuckDB but an INTERVAL in BigQuery -> DATE_DIFF(a, b, DAY).
- date +/- INTERVAL compared with a TIMESTAMP column: that side is cast to TIMESTAMP.
Anything else is left to sqlglot; if BigQuery still rejects it, the dry run fails and the caller decides
(agent/run.py blocks the query when a scan limit is on).
"""
from __future__ import annotations

import sqlglot
from sqlglot import exp

from warehouse.schema import DATE, TABLES, TS

TS_COLS = frozenset(n for cols in TABLES.values() for n, kind, _ in cols if kind == TS)
DATE_COLS = frozenset(n for cols in TABLES.values() for n, kind, _ in cols if kind == DATE)
_TS_TYPES = {exp.DataType.Type.TIMESTAMP, exp.DataType.Type.TIMESTAMPNTZ, exp.DataType.Type.DATETIME}
_CMP = (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE)


def _ts_type() -> exp.DataType:
    return exp.DataType.build("TIMESTAMPTZ")  # written as TIMESTAMP in BigQuery


def _is_date_col(e: exp.Expression) -> bool:
    return isinstance(e, exp.Column) and e.name.lower() in DATE_COLS


def _is_ts(e: exp.Expression) -> bool:
    if isinstance(e, exp.Column):
        return e.name.lower() in TS_COLS
    if isinstance(e, exp.TimestampTrunc):
        return _is_ts(e.this)
    return isinstance(e, exp.Cast) and e.to.this in (_TS_TYPES | {exp.DataType.Type.TIMESTAMPTZ})


def _is_date(e: exp.Expression) -> bool:
    if isinstance(e, exp.Column):
        return e.name.lower() in DATE_COLS
    if isinstance(e, exp.Cast):
        return e.to.this == exp.DataType.Type.DATE
    if isinstance(e, exp.TimestampTrunc):
        return _is_date(e.this)
    if isinstance(e, (exp.Add, exp.Sub)):  # date +/- INTERVAL
        return (_is_date(e.this) and isinstance(e.expression, exp.Interval)) or \
               (isinstance(e.this, exp.Interval) and _is_date(e.expression))
    return isinstance(e, (exp.CurrentDate, exp.Date, exp.DateAdd, exp.DateSub, exp.DateTrunc))


def _to_ts(e: exp.Expression) -> exp.Expression:
    return exp.Cast(this=e.copy(), to=_ts_type())


def _rewrite(node: exp.Expression) -> exp.Expression:
    # 1. TIMESTAMP stays TIMESTAMP (not DATETIME)
    if isinstance(node, exp.DataType) and node.this in _TS_TYPES:
        return _ts_type()
    # 2. timestamp column vs date value
    if isinstance(node, _CMP):
        a, b = node.this, node.expression
        if _is_ts(a) and _is_date(b):
            node.set("expression", _to_ts(b))
        elif _is_date(a) and _is_ts(b):
            node.set("this", _to_ts(a))
        return node
    if isinstance(node, exp.Between) and _is_ts(node.this):
        for k in ("low", "high"):
            if node.args.get(k) is not None and _is_date(node.args[k]):
                node.set(k, _to_ts(node.args[k]))
        return node
    # 3. strftime: DuckDB's strftime(fmt, x) form, then timestamp columns
    if isinstance(node, exp.TimeToStr):
        fmt = node.args.get("format")
        if isinstance(node.this, exp.Literal) and node.this.is_string and fmt is not None \
                and not isinstance(fmt, exp.Literal):
            node = exp.TimeToStr(this=fmt.copy(), format=node.this.copy())
    if isinstance(node, exp.TimeToStr) and _is_ts(node.this):
        return exp.Anonymous(this="FORMAT_TIMESTAMP", expressions=[node.args["format"].copy(), node.this.copy()])
    # 4. date_trunc on a DATE column; date - date
    if isinstance(node, exp.TimestampTrunc) and _is_date(node.this):
        return exp.DateTrunc(this=node.this.copy(), unit=node.args["unit"].copy())
    if isinstance(node, exp.Sub) and _is_date(node.this) and _is_date(node.expression) \
            and not isinstance(node.expression, exp.Interval):
        return exp.DateDiff(this=node.this.copy(), expression=node.expression.copy(), unit=exp.var("DAY"))
    # 5. date_part('unit', x)
    if isinstance(node, exp.Anonymous) and str(node.name).lower() == "date_part" and len(node.expressions) == 2:
        unit, val = node.expressions
        if isinstance(unit, exp.Literal) and unit.is_string:
            return exp.Extract(this=exp.var(unit.this.upper()), expression=val.copy())
    return node


def duckdb_to_bigquery(sql: str) -> str:
    tree = sqlglot.parse_one(sql, read="duckdb")
    return tree.transform(_rewrite).sql(dialect="bigquery")
