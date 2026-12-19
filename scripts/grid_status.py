"""Quick grid progress summary and accuracy by level so far.

    python scripts/grid_status.py
    python scripts/grid_status.py --save      # also append a dated snapshot to docs/grid_progress.md

Dollar figures are ESTIMATES (tokens x public paid price); nothing is billed on the free tier.
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import context as ctx  # noqa: E402
from agent.llm import LLM  # noqa: E402
from common.config import load_config, resolve  # noqa: E402
from meter.log import RunLog  # noqa: E402
from questions.check_gold import read_bank  # noqa: E402
from scripts.run_grid import avg_calls_per_run, days_left, grid_plan  # noqa: E402


def _num(v, fmt: str) -> str:
    return "-" if v is None or v != v else format(v, fmt)


def status(cfg: dict, log: RunLog, llm: LLM, bank: list[dict]) -> str:
    model = llm.resolve_model(cfg["grid"]["model"])
    total = len(grid_plan(bank, cfg))
    where = "model = ? AND target = 'duckdb' AND prompt_version = ?"
    p = [model, ctx.PROMPT_VERSION]
    done = int(log.query(f"""SELECT COUNT(*) AS n FROM (SELECT DISTINCT question_id, context_level, reasoning
                             FROM runs WHERE {where})""", p)["n"][0])
    errors = int(log.query(f"SELECT COUNT(*) AS n FROM runs WHERE {where} AND error IS NOT NULL", p)["n"][0])
    cpr = avg_calls_per_run(log, model)
    lines = [
        f"Grid ({model}, DuckDB, prompt {ctx.PROMPT_VERSION}): {done}/{total} runs done, {total - done} left",
        f"LLM requests today (Pacific day): {llm.calls_today()} used, {llm.calls_left_today()} left "
        f"of {llm.daily_cap}",
        f"Avg calls per run: {cpr:.2f}  ->  about {days_left(total - done, cpr, llm.daily_cap):.1f} days left",
        f"Runs with an error: {errors}",
        "",
        "Accuracy so far by level and reasoning (est. $ = estimate, scan = BigQuery dry run):",
    ]
    df = log.query(f"""
        WITH latest AS (SELECT * FROM runs WHERE {where}
          QUALIFY ROW_NUMBER() OVER (PARTITION BY question_id, context_level, reasoning ORDER BY created_at DESC) = 1)
        SELECT context_level AS level, CASE WHEN reasoning THEN 'on' ELSE 'off' END AS think,
               COUNT(*) AS n, SUM(CAST(correct AS INT)) AS right_,
               100.0 * AVG(CAST(correct AS INT)) AS pct,
               AVG(input_tokens + output_tokens + thinking_tokens) AS avg_tokens,
               AVG(est_cost_usd) AS avg_est_usd,
               AVG(bytes_estimated) / 1e6 AS avg_scan_mb
        FROM latest GROUP BY 1, 2 ORDER BY 1, 2""", p)
    if df.empty:
        lines.append("  (no runs yet)")
        return "\n".join(lines)
    lines.append(f"  {'level':<6}{'think':<6}{'n':>5}{'right':>7}{'%':>7}{'avg tok':>9}{'avg est $':>11}{'scan MB':>9}")
    for r in df.itertuples():
        lines.append(f"  {r.level:<6}{r.think:<6}{r.n:>5}{int(r.right_):>7}{_num(r.pct, '.1f'):>7}"
                     f"{_num(r.avg_tokens, '.0f'):>9}{_num(r.avg_est_usd, '.6f'):>11}{_num(r.avg_scan_mb, '.1f'):>9}")
    return "\n".join(lines)


HEADER = ("# Grid progress\n\nDated snapshots from `python scripts/grid_status.py --save`. "
          "Dollar figures are estimates (tokens x public paid price).\n")


def save_snapshot(text: str, path: Path, now: dt.datetime | None = None) -> None:
    """Append one dated snapshot; earlier snapshots are kept."""
    now = now or dt.datetime.now().astimezone()
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", encoding="utf-8") as f:
        if new:
            f.write(HEADER)
        f.write(f"\n## {now:%Y-%m-%d %H:%M %Z}\n\n```\n{text}\n```\n")


def main() -> int:
    ap = argparse.ArgumentParser(description="Grid progress and accuracy so far.")
    ap.add_argument("--save", action="store_true", help="append a dated snapshot to docs/grid_progress.md")
    a = ap.parse_args()
    cfg = load_config()
    text = status(cfg, RunLog(), LLM(cfg), read_bank())
    print(text)
    if a.save:
        path = resolve("docs/grid_progress.md")
        save_snapshot(text, path)
        print(f"\nsaved snapshot to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
