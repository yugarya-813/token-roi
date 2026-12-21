"""Run the grid: every bank question x every context level x reasoning off/on (main model).

    python scripts/run_grid.py --resume                  # the daily job
    python scripts/run_grid.py --ids Q001,Q013 --max-runs 5

- Queries run on local DuckDB. Each generated SQL also gets a free BigQuery dry run
  (bytes_estimated); nothing runs on BigQuery for real.
- Resumable: runs already in logs/runs.duckdb are skipped. LLM calls are cached, so a run cut
  short replays its finished calls for free next time.
- Stops cleanly when fewer than grid.min_calls_left requests are left today (Pacific day),
  or when the API says the quota is used up. Start it again tomorrow; it picks up where it stopped.
- One grid process at a time (logs/grid.lock).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import context as ctx  # noqa: E402
from agent.llm import LLM, DailyCapReached  # noqa: E402
from agent.run import BigQueryDryRun, DuckDBEngine, run_question  # noqa: E402
from common.config import load_config, resolve  # noqa: E402
from common.retry import RetryGaveUp  # noqa: E402
from meter.log import RunLog  # noqa: E402
from questions.check_gold import read_bank  # noqa: E402

DEFAULT_CALLS_PER_RUN = 2.1


class GridLocked(RuntimeError):
    pass


# ---------------------------------------------------------------- lock

def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":  # os.kill(pid, 0) would send CTRL_C on Windows; ask the OS instead
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class GridLock:
    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        if self.path.exists():
            try:
                info = json.loads(self.path.read_text())
            except (ValueError, OSError):
                info = {}
            if pid_alive(int(info.get("pid", -1))):
                raise GridLocked(f"another grid run is active (pid {info['pid']}, started {info.get('started')})")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"pid": os.getpid(), "started": dt.datetime.now().isoformat()}))
        return self

    def __exit__(self, *exc):
        try:
            if json.loads(self.path.read_text()).get("pid") == os.getpid():
                self.path.unlink()
        except (OSError, ValueError):
            pass


# ---------------------------------------------------------------- plan + progress

def grid_plan(bank: list[dict], cfg: dict, ids: list[str] | None = None) -> list[tuple[dict, str, bool]]:
    g = cfg["grid"]
    if ids:
        by_id = {q["id"]: q for q in bank}
        missing = [i for i in ids if i not in by_id]
        if missing:
            raise ValueError(f"unknown question ids: {missing}")
        qs = [by_id[i] for i in ids]
    else:
        qs = list(bank)
        random.Random(g["seed"]).shuffle(qs)
    return [(q, lv, bool(r)) for q in qs for lv in g["levels"] for r in g["reasoning"]]


def avg_calls_per_run(log: RunLog, model: str) -> float:
    df = log.query("SELECT AVG(llm_calls) AS a, COUNT(*) AS n FROM runs WHERE model = ?", [model])
    a, n = df["a"][0], int(df["n"][0])
    return float(a) if n and a == a else DEFAULT_CALLS_PER_RUN


def days_left(runs_left: int, calls_per_run: float, daily_cap: int) -> float:
    return runs_left * calls_per_run / daily_cap if daily_cap else float("inf")


def backfill_bytes(log: RunLog, dry_run, out=print) -> int:
    """Free dry runs for logged rows that have SQL that ran but no bytes_estimated yet."""
    df = log.query("""SELECT run_id, sql FROM runs
                      WHERE target = 'duckdb' AND sql IS NOT NULL AND bytes_estimated IS NULL
                        AND dry_run_error IS NULL
                        AND (error IS NULL OR (error NOT LIKE 'QueryError%' AND error NOT LIKE 'SqlRejected%'))""")
    for run_id, sql in zip(df["run_id"], df["sql"]):
        try:
            log.update_bytes(run_id, int(dry_run(sql)), None)
        except Exception as e:  # noqa: BLE001
            log.update_bytes(run_id, None, f"{type(e).__name__}: {str(e).splitlines()[0][:300]}")
    if len(df):
        out(f"backfilled bytes_estimated for {len(df)} logged runs")
    return len(df)


# ---------------------------------------------------------------- grid

def run_grid(*, bank, cfg, llm, engine, log: RunLog, dry_run=None, ids=None, max_runs=None,
             out=print) -> dict:
    model = llm.resolve_model(cfg["grid"]["model"])
    min_left = int(cfg["grid"]["min_calls_left"])
    if dry_run is not None:
        backfill_bytes(log, dry_run, out)
    plan = grid_plan(bank, cfg, ids)
    total = len(plan)
    todo = [(q, lv, r) for q, lv, r in plan
            if not log.exists(q["id"], lv, r, model, engine.name, ctx.PROMPT_VERSION)]
    done = total - len(todo)
    out(f"grid: {done}/{total} already logged, {len(todo)} to run, "
        f"{llm.calls_left_today()} LLM requests left today (Pacific day)")
    ran, stopped = 0, "finished"
    for q, lv, r in todo:
        if max_runs is not None and ran >= max_runs:
            stopped = "max-runs"
            break
        if llm.calls_left_today() < min_left:
            stopped = "daily cap"
            break
        try:
            row = run_question(q, lv, llm=llm, engine=engine, model=model, reasoning=r, cfg=cfg, dry_run=dry_run)
        except (DailyCapReached, RetryGaveUp) as e:
            stopped = f"quota: {e}"
            break
        log.append(row)
        ran += 1
        done += 1
        left_runs = total - done
        dl = days_left(left_runs, avg_calls_per_run(log, model), llm.daily_cap)
        out(f"[{done}/{total}] {q['id']} {lv} think={'on' if r else 'off'} "
            f"{'RIGHT' if row['correct'] else 'wrong'} calls={row['llm_calls']} "
            f"| calls left today {llm.calls_left_today()} | ~{dl:.1f} days left"
            + (f" | error: {row['error'][:60]}" if row["error"] else ""))
    if stopped != "finished" or done < total:
        out(f"stopped ({stopped}) at {done}/{total}. Run again (tomorrow after midnight Pacific if "
            f"the daily cap was hit); it resumes where it left off.")
    else:
        out(f"grid complete: {done}/{total}")
    return {"done": done, "total": total, "ran": ran, "stopped": stopped}


def main() -> int:
    ap = argparse.ArgumentParser(description="Run all questions x levels x reasoning; resumable.")
    ap.add_argument("--resume", action="store_true", help="(default) skip runs already logged")
    ap.add_argument("--ids", help="comma-separated subset of question ids (e.g. a smoke test)")
    ap.add_argument("--max-runs", type=int, help="stop after this many new runs")
    ap.add_argument("--no-dry-run", action="store_true", help="skip BigQuery dry runs (bytes_estimated)")
    ap.add_argument("--bank", help="question bank CSV (default questions/bank.csv), e.g. questions/unseen.csv")
    a = ap.parse_args()
    cfg = load_config()
    ids = [i.strip() for i in a.ids.split(",") if i.strip()] if a.ids else None
    try:
        with GridLock(resolve("logs/grid.lock")):
            bank = read_bank(Path(a.bank)) if a.bank else read_bank()
            run_grid(bank=bank, cfg=cfg, llm=LLM(cfg), engine=DuckDBEngine(), log=RunLog(),
                     dry_run=None if a.no_dry_run else BigQueryDryRun(), ids=ids, max_runs=a.max_runs)
    except GridLocked as e:
        print(f"not started: {e}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
