"""Run one question at one config, end to end, and log it.

    python -m agent.run --ids Q001,Q008 --levels L0,L3            # DuckDB, main model, reasoning off
    python -m agent.run --ids Q001 --levels L2 --reasoning --model compare --bigquery

Flow: context -> LLM writes SQL -> sql_guard -> run query (DuckDB, or BigQuery via warehouse/bq.py)
-> on error, send the error back and retry (max agent.max_sql_retries) -> LLM writes the final
answer as JSON -> grade with questions/grade.py -> one row in logs/runs.duckdb.
A model reply of CANNOT_ANSWER skips the query and answers "cannot_answer".
A run already logged for the same config is skipped unless --force.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import context as ctx  # noqa: E402
from agent.llm import LLM, LLMResult  # noqa: E402
from agent.sql_guard import SqlRejected, check  # noqa: E402
from common.config import load_config, resolve  # noqa: E402
from meter.log import RunLog, estimate_cost  # noqa: E402
from questions.check_gold import read_bank  # noqa: E402
from questions.grade import CANNOT_ANSWER, grade, parse_gold  # noqa: E402

_SQL_BLOCK = re.compile(r"```(?:sql)?\s*(.*?)```", re.S | re.I)
_NUM = re.compile(r"^-?\d+(\.\d+)?$")


class QueryError(RuntimeError):
    pass


# ---------------------------------------------------------------- parsing

def parse_sql_reply(text: str) -> tuple[str | None, bool]:
    """-> (sql, declined)."""
    t = (text or "").strip()
    if re.match(rf"^\W*{ctx.CANNOT}\b", t, re.I) or (ctx.CANNOT in t.upper() and "SELECT" not in t.upper()):
        return None, True
    m = _SQL_BLOCK.search(t)
    sql = (m.group(1) if m else t).strip()
    return (sql or None), False


def _clean_scalar(v):
    if isinstance(v, str):
        s = v.strip().replace(",", "").replace("$", "").strip()
        if s.casefold() == CANNOT_ANSWER:
            return CANNOT_ANSWER
        if _NUM.match(s):
            return float(s) if "." in s else int(s)
        return v.strip()
    return v


class AnswerParseError(ValueError):
    pass


def parse_answer_reply(text: str):
    """-> answer value; None if the model answered null. Raises AnswerParseError if unreadable."""
    t = (text or "").strip()
    m = re.search(r"\{.*\}", t, re.S)
    try:
        obj = json.loads(m.group(0) if m else t)
    except json.JSONDecodeError as e:
        raise AnswerParseError(f"could not parse the final answer: {t[:120]!r}") from e
    if not isinstance(obj, dict) or "answer" not in obj:
        raise AnswerParseError(f"final answer has no 'answer' field: {t[:120]!r}")
    v = obj["answer"]
    if isinstance(v, list):
        return [_clean_scalar(x) for x in v]
    return _clean_scalar(v)


# ---------------------------------------------------------------- query engines

class DuckDBEngine:
    name = "duckdb"

    def __init__(self, path: Path | None = None, timeout_s: float | None = None):
        import duckdb
        cfg = load_config()
        self.con = duckdb.connect(str(path or resolve(cfg["warehouse"]["duckdb_path"])), read_only=True,
                                  config={"enable_external_access": False})
        self.timeout_s = float(timeout_s if timeout_s is not None
                               else (cfg.get("agent") or {}).get("query_timeout_s", 30))

    def run(self, sql: str) -> dict:
        """A query still running after timeout_s is interrupted and raises QueryError("QueryTimeout: ...")."""
        import threading
        timed_out = threading.Event()

        def stop():
            timed_out.set()
            self.con.interrupt()
        timer = threading.Timer(self.timeout_s, stop) if self.timeout_s > 0 else None
        if timer:
            timer.daemon = True
            timer.start()
        try:
            cur = self.con.execute(sql)
            cols = [d[0] for d in cur.description]
            rows = cur.fetchmany(10_000)
        except Exception as e:  # noqa: BLE001
            if timed_out.is_set():
                raise QueryError(f"QueryTimeout: stopped after {self.timeout_s:g} s; write a simpler query "
                                 "(filter on claim_month, avoid cross joins)") from e
            raise QueryError(str(e).splitlines()[0][:500]) from e
        finally:
            if timer:
                timer.cancel()
        return {"columns": cols, "rows": [list(r) for r in rows], "bytes_estimated": None, "bytes_billed": 0}


class BigQueryEngine:
    name = "bigquery"

    def __init__(self, runner=None):
        from warehouse.bq import BigQueryRunner
        self.bq = runner or BigQueryRunner()

    def run(self, sql: str) -> dict:
        try:
            est = self.bq.dry_run(sql)
            res = self.bq.run(sql)
        except Exception as e:  # noqa: BLE001
            raise QueryError(str(e).splitlines()[0][:500]) from e
        cols = [f"col{i}" for i in range(len(res["rows"][0]))] if res["rows"] else []
        return {"columns": cols, "rows": res["rows"], "bytes_estimated": est, "bytes_billed": res["bytes_billed"]}


class BigQueryDryRun:
    """bytes_estimated for DuckDB-dialect SQL: translate to BigQuery, then a free dry run (cached).
    translate=True (default): warehouse/translate.py, which fixes the TIMESTAMP / date errors of plain sqlglot.
    translate=False: plain sqlglot, as when the pre-flight model was trained (Phase 6-7). Its draft-SQL
    features (dry run failed, MB scanned) keep that translation so the saved model sees what it learned from."""

    def __init__(self, runner=None, translate: bool = True):
        if runner is None:
            from warehouse.bq import BigQueryRunner
            runner = BigQueryRunner()
        self.bq, self.translate = runner, translate

    def __call__(self, sql: str) -> int:
        if self.translate:
            from warehouse.translate import duckdb_to_bigquery
            return self.bq.dry_run(duckdb_to_bigquery(sql))
        import sqlglot
        return self.bq.dry_run(sqlglot.transpile(sql, read="duckdb", write="bigquery")[0])


# ---------------------------------------------------------------- one run

def _scan_estimate(sql: str, engine, dry_run) -> tuple[int | None, str | None]:
    """(bytes, error) from a free dry run: the BigQuery engine's own, else the dry_run callable."""
    fn = engine.bq.dry_run if getattr(engine, "name", "") == "bigquery" else dry_run
    if fn is None:
        return None, "no dry run available for the scan limit"
    try:
        return int(fn(sql)), None
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {str(e).splitlines()[0][:300]}"


def _unchecked_reason(dry_run_error: str | None) -> str:
    if not dry_run_error or dry_run_error.startswith("no dry run"):
        return "no dry run available"
    msg = dry_run_error.split("prettyPrint=false:")[-1].strip()
    msg = re.sub(r"^[A-Za-z_]\w*(Error|Exception|Request): ", "", msg)  # drop "RuntimeError: " etc.
    return f"BigQuery dry run failed: {msg.splitlines()[0][:200]}"


def run_question(q: dict, level: str, *, llm: LLM, engine, model: str | None = None,
                 reasoning: bool = False, cfg: dict | None = None, today: dt.date | None = None,
                 dry_run=None, max_scan_bytes: int | None = None, block_unchecked: bool = False) -> dict:
    """dry_run: optional callable(sql) -> bytes; used for bytes_estimated when the engine has none.
    Its failure never fails the run (bytes_estimated NULL, reason in dry_run_error).
    max_scan_bytes: scan limit (router). Before the query runs, a free dry run (the BigQuery engine's own,
    else dry_run) estimates the scan; over the limit the query is not run, the error starts with
    "ScanTooLarge" and the run is graded wrong.
    block_unchecked: with a scan limit set and no estimate (no dry run, or it failed), the query is not run
    either (error starts with "ScanUnchecked"). Off, such a query runs (fails open)."""
    cfg = cfg or load_config()
    max_retries = int(cfg["agent"]["max_sql_retries"])
    max_rows = int(cfg["agent"]["result_rows_to_llm"])
    model_name = llm.resolve_model(model)
    calls: list[LLMResult] = []
    query_ms = 0

    def ask(prompt: str, json_mode: bool = False) -> str:
        r = llm.generate(prompt, model=model_name, reasoning=reasoning, json_mode=json_mode)
        calls.append(r)
        return r.text

    first = ctx.sql_prompt(q["question"], level, engine.name)
    reply = ask(first)
    sql, declined, result, error, retries = None, False, None, None, 0
    scan_est, scan_blocked, dry_run_error = None, False, None
    for attempt in range(max_retries + 1):
        sql, declined = parse_sql_reply(reply)
        if declined:
            error = None
            break
        try:
            if sql is None:
                raise SqlRejected("no SQL found in the reply")
            sql = check(sql, "bigquery" if engine.name == "bigquery" else "duckdb")
            if max_scan_bytes is not None:
                scan_est, dry_run_error = _scan_estimate(sql, engine, dry_run)
                if scan_est is not None and scan_est > max_scan_bytes:
                    scan_blocked = True
                    error = f"ScanTooLarge: dry run says {scan_est:,} bytes > limit {max_scan_bytes:,}; not run"
                    break
                if scan_est is None and block_unchecked:
                    scan_blocked = True
                    error = (f"ScanUnchecked: the scan of this query could not be checked "
                             f"({_unchecked_reason(dry_run_error)}); not run because the scan limit is on")
                    break
            t0 = time.perf_counter()
            try:
                result = engine.run(sql)
            finally:
                query_ms += int((time.perf_counter() - t0) * 1000)
            error = None
            break
        except (SqlRejected, QueryError) as e:
            error = f"{type(e).__name__}: {e}"
            if attempt < max_retries:
                retries += 1
                reply = ask(ctx.retry_prompt(first, sql or reply, str(e)))

    if declined:
        answer = CANNOT_ANSWER
    elif scan_blocked or result is None:
        answer = None
    else:
        rows = result["rows"]
        try:
            answer = parse_answer_reply(ask(ctx.answer_prompt(
                q["question"], sql, result["columns"], rows[:max_rows], len(rows)), json_mode=True))
            if answer is None:
                error = "model gave no answer (null)"
        except AnswerParseError as e:
            answer, error = None, str(e)

    bytes_estimated = (result or {}).get("bytes_estimated")
    if bytes_estimated is None:
        bytes_estimated = scan_est
    if dry_run is not None and result is not None and bytes_estimated is None and dry_run_error is None:
        try:
            bytes_estimated = int(dry_run(sql))
        except Exception as e:  # noqa: BLE001
            dry_run_error = f"{type(e).__name__}: {str(e).splitlines()[0][:300]}"

    if q.get("answer_type"):
        gold = parse_gold(q["gold_answer"], q["answer_type"])
        correct = answer is not None and grade(answer, gold, q["answer_type"], cfg["grading"]["rel_tol"])
    else:  # an ad-hoc question with no stored answer (router CLI): not graded
        correct = None
    tokens = {k: sum(getattr(c, k) for c in calls) for k in ("input_tokens", "output_tokens", "thinking_tokens")}
    bytes_billed = int((result or {}).get("bytes_billed") or 0)
    all_cached = bool(calls) and all(c.cached for c in calls)
    return {
        "run_id": uuid.uuid4().hex,
        "question_id": q["id"], "difficulty": q["difficulty"], "context_level": level,
        "reasoning": reasoning, "model": model_name, **tokens,
        "llm_calls": len(calls), "sql_retries": retries,
        "bytes_estimated": bytes_estimated, "bytes_billed": bytes_billed,
        # LLM latency as measured on each call (cached calls replay it) + query time measured now
        "latency_ms": sum(c.latency_ms for c in calls) + query_ms,
        "est_cost_usd": estimate_cost(model_name, tokens["input_tokens"], tokens["output_tokens"],
                                      tokens["thinking_tokens"], bytes_billed, on=today or dt.date.today()),
        "correct": None if correct is None else bool(correct), "error": error,
        "created_at": dt.datetime.now(dt.timezone.utc).replace(tzinfo=None),
        "target": engine.name, "sql": sql, "answer": json.dumps(answer, default=str),
        "gold_answer": q.get("gold_answer"), "prompt_version": ctx.PROMPT_VERSION, "llm_cached": all_cached,
        "dry_run_error": dry_run_error,
    }


# ---------------------------------------------------------------- CLI

def main() -> int:
    ap = argparse.ArgumentParser(description="Run bank questions through the agent and log each run.")
    ap.add_argument("--ids", required=True, help="comma-separated question ids, e.g. Q001,Q008")
    ap.add_argument("--levels", default="L0", help="comma-separated levels from L0,L1,L2,L3")
    ap.add_argument("--model", default="main", help="config role (main, compare) or a model name")
    ap.add_argument("--reasoning", action="store_true")
    ap.add_argument("--bigquery", action="store_true", help="run SQL on BigQuery instead of local DuckDB")
    ap.add_argument("--force", action="store_true", help="log a new row even if this config was already run")
    a = ap.parse_args()

    cfg = load_config()
    bank = {q["id"]: q for q in read_bank()}
    ids = [i.strip() for i in a.ids.split(",") if i.strip()]
    unknown = [i for i in ids if i not in bank]
    if unknown:
        print(f"unknown question ids: {unknown}")
        return 2
    llm, log = LLM(cfg), RunLog()
    engine = BigQueryEngine() if a.bigquery else DuckDBEngine()
    model = llm.resolve_model(a.model)
    for qid in ids:
        for level in [lv.strip() for lv in a.levels.split(",")]:
            if not a.force and log.exists(qid, level, a.reasoning, model, engine.name, ctx.PROMPT_VERSION):
                print(f"skip {qid} {level} (already logged)")
                continue
            row = run_question(bank[qid], level, llm=llm, engine=engine, model=model,
                               reasoning=a.reasoning, cfg=cfg)
            log.append(row)
            print(f"{qid} {level} {'RIGHT' if row['correct'] else 'wrong':<5} calls={row['llm_calls']} "
                  f"retries={row['sql_retries']} in={row['input_tokens']} out={row['output_tokens']} "
                  f"think={row['thinking_tokens']} est=${row['est_cost_usd']:.6f} answer={row['answer'][:60]}"
                  + (f" error={row['error'][:80]}" if row["error"] else ""), flush=True)
    print(f"LLM calls today: {llm.calls_today()} / cap {llm.daily_cap}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
