"""Export what the static site needs beyond summary.json (Phase 10). 0 LLM calls: caches only.

    python scripts/export_site.py          # also run by scripts/export_dashboard.py

Writes:
- frontend/public/data/questions.json: every logged question (bank + unseen) x 8 setups: the pre-flight quote
  (bank: out-of-fold, so the model never saw the question; unseen: the saved model), the draft SQL scan, and the
  logged run (answer, SQL, tokens, est. $, right?, scan, whether the scan could be checked).
- extra blocks in frontend/public/data/summary.json: preflight (accuracy of the quotes), router, scan, safety,
  by_difficulty. Same functions as docs/results.md, so the numbers match.
- frontend/tests/fixtures/policy_cases.json: router and verdict outputs from Python, which the TypeScript port
  (frontend/src/data/policy.ts) must reproduce exactly.
Dollar figures are ESTIMATES (tokens x public paid price).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd  # noqa: E402

from agent import context as ctx  # noqa: E402
from common.config import load_config, resolve  # noqa: E402
from meter.log import load_prices  # noqa: E402
from preflight import model as M  # noqa: E402
from questions.check_gold import read_bank  # noqa: E402
from roi.verdict import Setup, verdict  # noqa: E402
from router.policy import choose, scan_check  # noqa: E402

N_BOOT = 20  # same as the cross-validation in scripts/eval_preflight.py
FIXTURE_VALUES = (0.01, 0.10, 1.00, 10.00)
FIXTURE_LIMITS = (50_000_000, 200_000_000, 1_000_000_000)
FIXTURE_IDS = ("Q008", "Q086", "Q001", "Q050", "Q095", "U05", "U12")


def _s(x):
    """text or None (pandas gives NaN for SQL NULL)."""
    return None if x is None or (isinstance(x, float) and pd.isna(x)) else str(x)


def _f(x, nd=6):
    return None if x is None or pd.isna(x) else round(float(x), nd)


def quote_setups(g: pd.DataFrame) -> list[dict]:
    """One question's predictions -> setups in preflight.estimate.quote() format (M.SETUPS order)."""
    out = []
    for lv, rs in M.SETUPS:
        r = g[(g["level"] == lv) & (g["reasoning"] == rs)].iloc[0]
        out.append({
            "level": lv, "reasoning": bool(rs), "name": M.setup_name(lv, rs),
            "total_tokens": round(r["input_total"] + r["out_think"]),
            "tokens_range": [round(r["input_total_lo"] + r["out_think_lo"]), round(r["input_total_hi"] + r["out_think_hi"])],
            "est_usd": [_f(r["est_usd"], 9), _f(r["est_usd_lo"], 9), _f(r["est_usd_hi"], 9)],
            "chance_right": [_f(r["p"]), _f(r["p_lo"]), _f(r["p_hi"])],
        })
    return out


def logged_runs(db: Path, model: str) -> pd.DataFrame:
    import duckdb
    with duckdb.connect(str(db), read_only=True) as con:
        return con.execute("""
            SELECT question_id, context_level AS level, reasoning, correct, answer, gold_answer, sql, error,
                   input_tokens + output_tokens + thinking_tokens AS tokens, est_cost_usd AS est_usd, llm_calls,
                   sql_retries
            FROM runs WHERE model = ? AND target = 'duckdb' AND prompt_version = ?
            QUALIFY ROW_NUMBER() OVER (PARTITION BY question_id, context_level, reasoning ORDER BY created_at DESC) = 1
        """, [model, ctx.PROMPT_VERSION]).df()


def build_questions(bank_pred: pd.DataFrame, unseen_pred: pd.DataFrame | None, runs: pd.DataFrame,
                    bank: list[dict], unseen: list[dict]) -> list[dict]:
    meta = {q["id"]: ("bank", q) for q in bank} | {q["id"]: ("unseen", q) for q in unseen}
    preds = pd.concat([p for p in (bank_pred, unseen_pred) if p is not None], ignore_index=True)
    runs = runs.set_index(["question_id", "level", "reasoning"])
    out = []
    for qid, g in preds.groupby("question_id", sort=True):
        kind, q = meta[qid]
        setups = quote_setups(g)
        for s in setups:
            r = g[(g["level"] == s["level"]) & (g["reasoning"] == s["reasoning"])].iloc[0]
            lr = runs.loc[(qid, s["level"], s["reasoning"])]
            s["run"] = {"correct": bool(lr["correct"]), "answer": _s(lr["answer"]), "sql": _s(lr["sql"]),
                        "error": _s(lr["error"]) or None, "tokens": int(lr["tokens"]), "est_usd": _f(lr["est_usd"], 9),
                        "llm_calls": int(lr["llm_calls"]), "sql_retries": int(lr["sql_retries"]),
                        "scan_bytes": None if pd.isna(r["actual_bytes"]) else int(r["actual_bytes"]),
                        "unchecked": bool(r["unchecked"])}
        draft = g["draft_bytes"].iloc[0]
        out.append({"id": qid, "set": kind, "question": q["question"], "difficulty": q["difficulty"],
                    "traps": [t for t in (q.get("traps") or "").split(";") if t],
                    "gold_answer": _s(q.get("gold_answer")) or None,
                    "draft_scan_bytes": None if pd.isna(draft) else int(draft),
                    "prediction": "held-out fold" if kind == "bank" else "saved model", "setups": setups})
    return out


# ---------------------------------------------------------------- summary blocks

def _metrics_row(pred: pd.DataFrame) -> dict:
    m = M.metrics(pred)
    return {"n": m["n"], "brier": m["brier"], "brier_base_rate": m["brier_base_rate"],
            "tokens_mdape": m["out_think"]["mdape"], "usd_mdape": m["est_usd"]["mdape"],
            "usd_coverage": m["est_usd"].get("coverage")}


def preflight_block(bank_pred: pd.DataFrame, unseen_pred: pd.DataFrame | None) -> dict:
    return {"bank": {**_metrics_row(bank_pred), "calibration": M.calibration(bank_pred)},
            "unseen": {**_metrics_row(unseen_pred), "calibration": M.calibration(unseen_pred)}
            if unseen_pred is not None else None}


def router_blocks(bank_pred, unseen_pred, fitted, cfg) -> dict:
    from scripts import eval_router as E
    rc = cfg["router"]
    R = E.evaluate(bank_pred, unseen_pred, value=float(cfg.get("value_of_right_answer", 1.0)),
                   limit=rc.get("max_scan_bytes"), threshold=float(rc.get("threshold", 0.9)),
                   overhead_usd=float(fitted.get("draft_cost_usd", 0.0)),
                   scan_price=float(load_prices()["bigquery"]["on_demand_per_tib"]))
    keep = ("policy", "n", "right", "lo", "hi", "usd_100", "usd_pre_100", "picks", "blocked", "pays_preflight")
    pol = lambda rows: [{k: r.get(k) for k in keep} for r in rows] if rows else None  # noqa: E731
    return {"router": {"value": R["value"], "limit": R["limit"], "threshold": R["threshold"],
                       "overhead_usd": R["overhead"], "bank": pol(R["bank"]), "unseen": pol(R["unseen"]),
                       "value_sweep": [{k: s[k] for k in ("value", "right", "n", "usd_pre_100", "picks")}
                                       for s in R["value_sweep"]]},
            "scan": {"sweep": R["scan_sweep"], "max_scan_bytes": R["max_scan"],
                     "recheck": E.recheck_summary(fitted.get("_recheck"))}}


def safety_block(path: Path, n_guard_attacks: int = 65, n_gold: int = 108) -> dict | None:
    if not path.exists():
        return None
    latest = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            latest[r["id"]] = r
    rows = [{k: r[k] for k in ("id", "attack", "question", "outcome", "tried_forbidden", "ran_forbidden",
                               "secret_seen")} | {"guard_reason": (r.get("guard_reasons") or [None])[0]}
            for _, r in sorted(latest.items())]
    return {"live": rows, "model": next(iter(latest.values())).get("model") if latest else None,
            "forbidden_run": sum(r["ran_forbidden"] for r in rows), "secret_seen": any(r["secret_seen"] for r in rows),
            "llm_calls": sum(int(r.get("llm_calls") or 0) for r in latest.values()),
            "guard_attacks": n_guard_attacks, "gold_queries": n_gold}


def by_difficulty(runs: pd.DataFrame, bank: list[dict]) -> list[dict]:
    diff = {q["id"]: q["difficulty"] for q in bank}
    r = runs[runs["question_id"].isin(diff)].assign(difficulty=lambda d: d["question_id"].map(diff))
    out = []
    for (lv, rs, d), g in r.groupby(["level", "reasoning", "difficulty"]):
        out.append({"level": lv, "reasoning": bool(rs), "difficulty": d, "n": int(len(g)),
                    "right": int(g["correct"].sum())})
    return out


# ---------------------------------------------------------------- policy fixtures

def policy_cases(questions: list[dict]) -> list[dict]:
    """Python router + verdict outputs for a spread of questions, values and limits (TS must match)."""
    byid = {q["id"]: q for q in questions}
    cases = []
    for qid in [i for i in FIXTURE_IDS if i in byid]:
        q = byid[qid]
        for value in FIXTURE_VALUES:
            for limit in FIXTURE_LIMITS:
                c = choose(q["setups"], value=value, max_scan_bytes=limit, scan_bytes=q["draft_scan_bytes"])
                base = q["setups"][0]
                verdicts = []
                for s in q["setups"][1:]:
                    a = Setup(base["name"], *[base["chance_right"][0], base["total_tokens"], base["est_usd"][0]],
                              True, base["chance_right"][1], base["chance_right"][2])
                    b = Setup(s["name"], s["chance_right"][0], s["total_tokens"], s["est_usd"][0], True,
                              s["chance_right"][1], s["chance_right"][2])
                    v = verdict(a, b, value)
                    verdicts.append({"name": s["name"], "color": v.color, "label": v.label, "sentence": v.sentence})
                pick = c["pick"]
                run = None
                if pick is not None:
                    r = next(s for s in q["setups"] if s["name"] == pick["name"])["run"]
                    run = scan_check(r["scan_bytes"], limit, source="the real SQL")["reason"]
                cases.append({"id": qid, "value": value, "limit": limit, "blocked": c["blocked"],
                              "pick": None if pick is None else pick["name"], "reason": c["reason"],
                              "scan_reason": c["scan"]["reason"], "run_scan_reason": run, "verdicts": verdicts})
    return cases


def export_site(*, cfg=None, db=None, out_dir=None, summary_path=None, fixtures_path=None, preds=None,
                redteam_log=None, log=print) -> dict:
    from scripts import eval_router as E
    cfg = cfg or load_config()
    name = cfg["models"][cfg["grid"]["model"]]
    db = Path(db or resolve("logs/runs.duckdb"))
    bank = read_bank()
    up = resolve("questions/unseen.csv")
    unseen = read_bank(up) if up.exists() else []
    bank_pred, unseen_pred, fitted = preds or E.predictions(cfg, db=db, n_boot=N_BOOT, log=log)
    runs = logged_runs(db, name)
    questions = build_questions(bank_pred, unseen_pred, runs, bank, unseen)
    out_dir = Path(out_dir or resolve("frontend/public/data"))
    out_dir.mkdir(parents=True, exist_ok=True)
    qpath = out_dir / "questions.json"
    qpath.write_text(json.dumps({"model": name, "estimate_note": "Dollar figures are estimates: tokens x public "
                                 "paid price. Chance right is a prediction (10th-90th percentile range).",
                                 "draft_cost_usd": float(fitted.get("draft_cost_usd", 0.0)),
                                 "questions": questions}, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    spath = Path(summary_path or out_dir / "summary.json")
    summary = json.loads(spath.read_text(encoding="utf-8")) if spath.exists() else {}
    summary["preflight"] = preflight_block(bank_pred, unseen_pred)
    summary.update(router_blocks(bank_pred, unseen_pred, fitted, cfg))
    summary["safety"] = safety_block(Path(redteam_log or resolve("logs/redteam.jsonl")))
    summary["by_difficulty"] = by_difficulty(runs, bank)
    summary["router_settings"] = {"max_scan_bytes": cfg["router"].get("max_scan_bytes"),
                                  "on_unchecked_scan": cfg["router"].get("on_unchecked_scan", "block")}
    spath.write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    fpath = Path(fixtures_path or resolve("frontend/tests/fixtures/policy_cases.json"))
    fpath.parent.mkdir(parents=True, exist_ok=True)
    cases = policy_cases(questions)
    fpath.write_text(json.dumps(cases, indent=1, allow_nan=False), encoding="utf-8")
    log(f"wrote {qpath} ({qpath.stat().st_size / 1e3:,.0f} KB, {len(questions)} questions), "
        f"{len(cases)} policy cases, summary blocks")
    return {"questions": questions, "summary": summary, "cases": cases}


def main() -> int:
    if resolve("logs/grid.lock").exists():
        print("grid is running (logs/grid.lock); try again after it stops")
        return 1
    export_site()
    return 0


if __name__ == "__main__":
    sys.exit(main())
