"""Build the agent's prompts for context levels L0-L3.

L0: table and column names with types (warehouse/schema.py)
L1: + table/column descriptions and sample values   (schema_docs.yaml `tables`)
L2: + business definitions                            (schema_docs.yaml `definitions`)
L3: + 3 example questions with correct SQL            (schema_docs.yaml `examples`)
Each level contains everything from the level below.
"""
from __future__ import annotations

import json
from functools import lru_cache

import yaml

from common.config import resolve
from warehouse.schema import TABLES, bq_columns

LEVELS = ("L0", "L1", "L2", "L3")
PROMPT_VERSION = "p1"
CANNOT = "CANNOT_ANSWER"

ENGINES = {
    "duckdb": "DuckDB",
    "bigquery": "BigQuery Standard SQL (tables are in the default dataset; use unqualified table names)",
}


@lru_cache(maxsize=1)
def load_docs() -> dict:
    return yaml.safe_load(resolve("warehouse/schema_docs.yaml").read_text(encoding="utf-8"))


def _fmt_sample(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return str(v).lower()
    return str(v)


def _tables(level: str) -> str:
    docs = load_docs()["tables"]
    out = []
    for t in TABLES:
        cols = bq_columns(t)
        if level == "L0":
            out.append(f"{t}({', '.join(f'{n} {typ}' for n, typ, _ in cols)})")
            continue
        out.append(f"Table {t}: {docs[t]['description']}")
        for n, typ, _ in cols:
            c = docs[t]["columns"][n]
            samples = ", ".join(_fmt_sample(v) for v in c["samples"])
            out.append(f"  - {n} {typ}: {c['description']} e.g. {samples}")
    return "\n".join(out)


def _definitions() -> str:
    out = []
    for key, d in load_docs()["definitions"].items():
        line = f"- {key}: {d['rule'].strip()}"
        if d.get("sql"):
            line += f"\n  SQL: {d['sql']}"
        out.append(line)
    return "\n".join(out)


def _examples() -> str:
    out = []
    for e in load_docs()["examples"]:
        out.append(f"Question: {e['question']}\n```sql\n{e['sql'].strip()}\n```")
    return "\n\n".join(out)


def build_context(level: str) -> str:
    if level not in LEVELS:
        raise ValueError(f"unknown context level {level!r}")
    i = LEVELS.index(level)
    parts = ["## Tables\n" + _tables(level)]
    if i >= 2:
        parts.append("## Business definitions\n" + _definitions())
    if i >= 3:
        parts.append("## Example questions with correct SQL\n" + _examples())
    return "\n\n".join(parts)


def sql_prompt(question: str, level: str, target: str = "duckdb") -> str:
    return f"""You are a careful data analyst for an insurance company. Answer the question by writing one SQL query.

Database engine: {ENGINES[target]}

Rules:
- Write exactly one read-only SELECT query that uses only the tables below.
- Make the query return the answer itself: one row with one value, or for "which" / "list" questions one row per item in the requested order with the item in the first column.
- If the data cannot answer the question, reply with {CANNOT}: <short reason> instead of SQL.
- Reply with only the SQL in a ```sql code block (or the {CANNOT} line).

{build_context(level)}

## Question
{question}"""


def retry_prompt(first_prompt: str, sql: str, error: str) -> str:
    return f"""{first_prompt}

## Your previous attempt
```sql
{sql}
```
It failed with this error:
{error}

Write a corrected query (or reply {CANNOT}: <reason> if the data cannot answer the question)."""


def answer_prompt(question: str, sql: str, columns: list[str], rows: list[list], total_rows: int) -> str:
    shown = json.dumps([dict(zip(columns, r)) for r in rows], default=str)
    more = f" (showing the first {len(rows)} of {total_rows} rows)" if total_rows > len(rows) else ""
    return f"""Question: {question}

This SQL was run to answer it:
```sql
{sql}
```
Result{more}:
{shown}

Give the final answer as JSON: {{"answer": <value>}}
- A single number: the number only (no units, no thousands separators, no rounding beyond what the result shows).
- A list: a JSON array of the items, in the order the question asks for.
- If the result cannot answer the question: {{"answer": "cannot_answer"}}."""
