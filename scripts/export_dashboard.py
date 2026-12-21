"""Export grid results for the frontend: logs/runs.duckdb (read-only) -> frontend/public/data/summary.json.

    python scripts/export_dashboard.py

If the grid is running (logs/grid.lock exists) it prints a message and does not open the database.
Every number comes from logged runs. Dollar figures are ESTIMATES (tokens x public paid price).
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import context as ctx  # noqa: E402
from common.config import load_config, resolve  # noqa: E402
from questions.check_gold import read_bank  # noqa: E402
from roi.verdict import Setup, verdict  # noqa: E402
from scripts.run_grid import grid_plan  # noqa: E402

SAMPLE_ID = "Q008"
EST_NOTE = "Dollar figures are estimates: tokens x public paid price per token (no money was spent)."


def _latest(con, model: str):
    return con.execute("""
        SELECT question_id, difficulty, context_level AS level, reasoning, correct,
               input_tokens + output_tokens + thinking_tokens AS tokens, est_cost_usd AS est_usd,
               bytes_estimated
        FROM runs WHERE model = ? AND target = 'duckdb' AND prompt_version = ?
        QUALIFY ROW_NUMBER() OVER (PARTITION BY question_id, context_level, reasoning
                                   ORDER BY created_at DESC) = 1""", [model, ctx.PROMPT_VERSION]).df()


def _agg(df) -> dict:
    n = int(len(df))
    right = int(df["correct"].sum()) if n else 0
    scan = df["bytes_estimated"].dropna()
    return {"n": n, "right": right, "accuracy": right / n if n else None,
            "avg_tokens": float(df["tokens"].mean()) if n else None,
            "avg_est_usd": float(df["est_usd"].mean()) if n else None,
            "avg_scan_mb": float(scan.mean() / 1e6) if len(scan) else None}


def build_summary(df, bank: list[dict], cfg: dict, sample_id: str = SAMPLE_ID, value: float | None = None) -> dict:
    value = float(cfg.get("value_of_right_answer", 1.0)) if value is None else value
    levels, reasonings = cfg["grid"]["levels"], [bool(r) for r in cfg["grid"]["reasoning"]]
    by_config = []
    for lv in levels:
        for r in reasonings:
            sub = df[(df["level"] == lv) & (df["reasoning"] == r)]
            by_config.append({"level": lv, "reasoning": r, **_agg(sub)})

    q = next(q for q in bank if q["id"] == sample_id)
    medium = df[df["difficulty"] == q["difficulty"]]
    rows = {}
    for lv in levels:
        for r in reasonings:
            run = df[(df["question_id"] == sample_id) & (df["level"] == lv) & (df["reasoning"] == r)]
            peers = medium[(medium["level"] == lv) & (medium["reasoning"] == r)]
            if run.empty or peers.empty:
                continue
            run = run.iloc[0]
            rows[(lv, r)] = {"level": lv, "reasoning": r, "tokens": int(run["tokens"]),
                             "est_usd": float(run["est_usd"]), "correct": bool(run["correct"]),
                             "chance_right": float(peers["correct"].mean()), "chance_n": int(len(peers))}
    base_key = (levels[0], False)
    base = rows.get(base_key)
    for key, row in rows.items():
        if base is None or key == base_key:
            row["verdict"] = None
            continue
        a = Setup(f"{base['level']} without reasoning", base["chance_right"], base["tokens"], base["est_usd"])
        b = Setup(f"{row['level']} {'with' if row['reasoning'] else 'without'} reasoning",
                  row["chance_right"], row["tokens"], row["est_usd"])
        row["verdict"] = verdict(a, b, value).as_dict()

    return {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "model": cfg["models"][cfg["grid"]["model"]],
        "runs_logged": int(len(df)),
        "runs_total": len(grid_plan(bank, cfg)),
        "questions_logged": int(df["question_id"].nunique()),
        "value_of_right_answer": value,
        "estimate_note": EST_NOTE,
        "by_config": by_config,
        "sample": {"id": sample_id, "question": q["question"], "difficulty": q["difficulty"],
                   "baseline": {"level": base_key[0], "reasoning": base_key[1]},
                   "chance_right_basis": f"share of logged {q['difficulty']} questions this setup got right",
                   "configs": list(rows.values())},
    }


def export(db: Path, out: Path, lock: Path, *, bank=None, cfg=None, log=print) -> bool:
    if lock.exists():
        log(f"grid is running ({lock} exists); not opening {db}. Try again after it stops.")
        return False
    import duckdb
    cfg = cfg or load_config()
    bank = bank or read_bank()
    model = cfg["models"][cfg["grid"]["model"]]
    with duckdb.connect(str(db), read_only=True) as con:
        df = _latest(con, model)
    df = df[df["question_id"].isin({q["id"] for q in bank})]  # other question sets (e.g. unseen.csv) stay out
    summary = build_summary(df, bank, cfg)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    log(f"wrote {out}: {summary['runs_logged']}/{summary['runs_total']} runs, "
        f"{len(summary['sample']['configs'])} sample configs")
    return True


def main() -> int:
    export(resolve("logs/runs.duckdb"), resolve("frontend/public/data/summary.json"), resolve("logs/grid.lock"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
