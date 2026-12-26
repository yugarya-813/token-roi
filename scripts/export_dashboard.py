"""Export grid results for the frontend: logs/runs.duckdb (read-only) -> frontend/public/data/summary.json.

    python scripts/export_dashboard.py                  # summary.json, then scripts/export_site.py
    python scripts/export_dashboard.py --summary-only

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
from scripts.analyze import best_value, compare, frontier, name, wilson  # noqa: E402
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


def unseen_summary(df, unseen: list[dict], cfg: dict) -> dict | None:
    """Per-setup results on the unseen questions (questions/unseen.csv), or None if none are logged."""
    sub = df[df["question_id"].isin({q["id"] for q in unseen})]
    if sub.empty:
        return None
    levels, reasonings = cfg["grid"]["levels"], [bool(r) for r in cfg["grid"]["reasoning"]]
    return {"questions_logged": int(sub["question_id"].nunique()), "questions_total": len(unseen),
            "runs_logged": int(len(sub)), "runs_total": len(grid_plan(unseen, cfg)),
            "by_config": [{"level": lv, "reasoning": r,
                           **_agg(sub[(sub["level"] == lv) & (sub["reasoning"] == r)])}
                          for lv in levels for r in reasonings]}


def _slug(level: str, reasoning: bool) -> str:
    return f"{level}-{'on' if reasoning else 'off'}"


def wall_block(df, bank: list[dict], cfg: dict) -> dict:
    """One row per bank question, one character per setup: 1 right, 0 wrong, - not logged (home question wall)."""
    setups = [(lv, bool(r)) for lv in cfg["grid"]["levels"] for r in cfg["grid"]["reasoning"]]
    seen = {(r.question_id, r.level, bool(r.reasoning)): bool(r.correct) for r in df.itertuples()}
    marks = {None: "-", True: "1", False: "0"}
    return {"setups": [_slug(lv, r) for lv, r in setups],
            "questions": [{"id": q["id"], "difficulty": q["difficulty"], "question": q["question"],
                           "right": "".join(marks[seen.get((q["id"], lv, r))] for lv, r in setups)} for q in bank]}


def budget_block(df, by_config: list[dict], value: float) -> dict | None:
    """Best-value setup (same rule as docs/results.md: a green verdict and a real gain by McNemar) and how every
    setup compares with it on the same questions. None until every setup has logged runs."""
    if any(not c["n"] for c in by_config):
        return None
    rows = [{"level": c["level"], "reasoning": c["reasoning"], "name": name(c["level"], c["reasoning"]),
             "acc": c["accuracy"], "tokens": c["avg_tokens"], "usd": c["avg_est_usd"], "n": c["n"],
             "right": c["right"]} for c in by_config]
    best = best_value(df, frontier(rows)[0], value)
    out = []
    for r in rows:
        lo, hi = wilson(r["right"], r["n"])
        c = compare(df, r, best, value)  # gained: the best-value setup is right where this one is wrong
        out.append({"setup": _slug(r["level"], r["reasoning"]), "n": r["n"], "right": r["right"], "lo": lo, "hi": hi,
                    "est_usd": r["usd"], "best_fixes": c["gained"], "best_breaks": c["lost"], "p": c["p"],
                    "real": c["real"]})
    return {"value": value, "best": _slug(best["level"], best["reasoning"]), "setups": out}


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
        "wall": wall_block(df, bank, cfg),
        "budget": budget_block(df, by_config, value),
        "sample": {"id": sample_id, "question": q["question"], "difficulty": q["difficulty"],
                   "baseline": {"level": base_key[0], "reasoning": base_key[1]},
                   "chance_right_basis": f"share of logged {q['difficulty']} questions this setup got right",
                   "configs": list(rows.values())},
    }


def export(db: Path, out: Path, lock: Path, *, bank=None, unseen=None, cfg=None, log=print) -> bool:
    if lock.exists():
        log(f"grid is running ({lock} exists); not opening {db}. Try again after it stops.")
        return False
    import duckdb
    cfg = cfg or load_config()
    bank = bank or read_bank()
    model = cfg["models"][cfg["grid"]["model"]]
    if unseen is None:
        unseen_path = resolve("questions/unseen.csv")
        unseen = read_bank(unseen_path) if unseen_path.exists() else []
    with duckdb.connect(str(db), read_only=True) as con:
        all_runs = _latest(con, model)
    df = all_runs[all_runs["question_id"].isin({q["id"] for q in bank})]  # other question sets stay out
    summary = build_summary(df, bank, cfg)
    summary["unseen"] = unseen_summary(all_runs, unseen, cfg) if unseen else None
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    u = summary["unseen"]
    log(f"wrote {out}: {summary['runs_logged']}/{summary['runs_total']} runs, "
        f"{len(summary['sample']['configs'])} sample configs"
        + (f", unseen {u['runs_logged']}/{u['runs_total']} runs" if u else ", no unseen runs"))
    return True


def main() -> int:
    ok = export(resolve("logs/runs.duckdb"), resolve("frontend/public/data/summary.json"), resolve("logs/grid.lock"))
    if ok and "--summary-only" not in sys.argv:
        from scripts.export_site import export_site  # questions.json, router/scan/safety blocks, policy fixtures
        export_site()
    return 0


if __name__ == "__main__":
    sys.exit(main())
