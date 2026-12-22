"""Pre-flight quote for a new question: per setup, predicted tokens, est. $ and chance right, with ranges.

    python -m preflight.estimate "How many open claims in Texas in Q2 2025?"

Uses the trained preflight/model.json (scripts/eval_preflight.py). Requests made for a new question:
1 countTokens (prompt tokens = base(level) + count(question)) and, when the model uses draft-SQL features,
1 LLM call for the draft plus a free BigQuery dry run. Both are cached, so asking again costs nothing.
Dollar figures are ESTIMATES (tokens x public paid price in meter/prices.yaml).
"""
from __future__ import annotations

import sys
from pathlib import Path

from common.config import load_config, resolve
from preflight import model as M
from roi.verdict import Setup, fmt_usd, verdict

MODEL_PATH = resolve("preflight/model.json")


def quote(question: str, *, count=None, draft=None, fitted: dict | None = None, value: float | None = None,
          cfg: dict | None = None) -> dict:
    """count(text) -> int: token counter (default: LLM.count_tokens).
    draft(question) -> draft dict or None: draft SQL + dry run (default: preflight.draft.make_draft; only
    called when the model uses draft features)."""
    cfg = cfg or load_config()
    fitted = fitted or M.load(MODEL_PATH)
    value = float(cfg.get("value_of_right_answer", 1.0)) if value is None else value
    if count is None or (draft is None and fitted["design"]["use_draft"]):
        from agent.llm import LLM
        llm = LLM(cfg)
        count = count or llm.count_tokens
        if draft is None and fitted["design"]["use_draft"]:
            from agent.run import BigQueryDryRun
            from preflight.draft import make_draft
            dry = BigQueryDryRun(translate=False)  # the translation the model was trained with
            draft = lambda q: make_draft(q, llm, dry)  # noqa: E731
    from preflight.tokens import PromptTokens
    pt = PromptTokens(count, offset=fitted.get("offset"))
    pt._base.update({k: int(v) for k, v in (fitted.get("base_tokens") or {}).items()})
    tokens = {lv: pt(question, lv) for lv in M.LEVELS}
    d = draft(question) if fitted["design"]["use_draft"] else None
    rows = M.feature_rows(question, tokens, d)
    pred = M.predict(fitted, rows, fitted["model_name"])

    setups = []
    for _, r in pred.iterrows():
        tot = r["input_total"] + r["out_think"]
        setups.append({
            "level": r["level"], "reasoning": bool(r["reasoning"]), "name": M.setup_name(r["level"], r["reasoning"]),
            "prompt_tokens": int(tokens[r["level"]]),
            "input_tokens": [round(r["input_total"]), round(r["input_total_lo"]), round(r["input_total_hi"])],
            "output_thinking_tokens": [round(r["out_think"]), round(r["out_think_lo"]), round(r["out_think_hi"])],
            "total_tokens": round(tot),
            "calls": round(float(r["calls"]), 2),
            "est_usd": [float(r["est_usd"]), float(r["est_usd_lo"]), float(r["est_usd_hi"])],
            "chance_right": [float(r["p"]), float(r["p_lo"]), float(r["p_hi"])],
        })
    base = setups[0]
    for s in setups:
        if s is base:
            s["verdict"] = None
            continue
        a = Setup(base["name"], base["chance_right"][0], base["total_tokens"], base["est_usd"][0], True,
                  base["chance_right"][1], base["chance_right"][2])
        b = Setup(s["name"], s["chance_right"][0], s["total_tokens"], s["est_usd"][0], True,
                  s["chance_right"][1], s["chance_right"][2])
        s["verdict"] = verdict(a, b, value).as_dict()
    ok = [s for s in setups if s["chance_right"][0] >= fitted.get("threshold", 0.9)]
    pick = min(ok, key=lambda s: s["est_usd"][0]) if ok else max(setups, key=lambda s: s["chance_right"][0])
    return {"question": question, "model": fitted["model_name"], "setups": setups, "pick": pick["name"],
            "pick_rule": f"cheapest setup with predicted chance right >= {fitted.get('threshold', 0.9):.0%}",
            "preflight_cost_usd": float(fitted.get("draft_cost_usd", 0.0)) if fitted["design"]["use_draft"] else 0.0,
            "draft": None if d is None else {k: d.get(k) for k in ("declined", "bytes", "dry_error")},
            "trained_on_questions": fitted["n_questions"],
            "estimate_note": "Dollar figures are estimates: tokens x public paid price. Chance right is a "
                             "prediction (10th-90th percentile range)."}


def format_quote(q: dict) -> str:
    lines = [f"Question: {q['question']}", f"Model: {q['model']} (trained on {q['trained_on_questions']} questions)", "",
             f"{'Setup':<20} {'Chance right (range)':<22} {'Tokens':>7} {'Est. $ (80% range)':<28} Calls"]
    for s in q["setups"]:
        p, u = s["chance_right"], s["est_usd"]
        lines.append(f"{s['name']:<20} {p[0]:>4.0%} ({p[1]:.0%}-{p[2]:.0%}){'':<8} {s['total_tokens']:>7,} "
                     f"{fmt_usd(u[0]):>9} ({fmt_usd(u[1])}-{fmt_usd(u[2])}){'':<3} {s['calls']}")
    lines += ["", f"Pick: {q['pick']} ({q['pick_rule']}).",
              f"Pre-flight cost of this quote: about est. {fmt_usd(q['preflight_cost_usd'])} (draft SQL call).",
              q["estimate_note"]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print('usage: python -m preflight.estimate "question"')
        return 2
    print(format_quote(quote(" ".join(argv))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
