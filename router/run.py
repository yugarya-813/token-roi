"""Route one question: pre-flight quote -> router pick (value rule + scan limit) -> optionally run it.

    python -m router.run "How many open claims in Texas in Q2 2025?"
    python -m router.run --id Q008 --run                 # bank or unseen question: graded vs its stored answer
    python -m router.run --id Q008 --max-scan-mb 50      # try a tighter scan limit
    python -m router.run "..." --value 0.10 --run        # a right answer worth $0.10

A new question costs 1 countTokens request + 1 draft SQL call (both cached afterwards); --run adds the
answer run itself (usually 2 calls). Runs are not written to logs/runs.duckdb unless --log is given (graded
questions only). Dollar figures are ESTIMATES (tokens x public paid price).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.config import load_config, resolve  # noqa: E402
from roi.verdict import fmt_usd  # noqa: E402
from router.policy import choose, scan_check  # noqa: E402


def find_question(qid: str) -> dict | None:
    from questions.check_gold import read_bank
    for path in (resolve("questions/bank.csv"), resolve("questions/unseen.csv")):
        if path.exists():
            for q in read_bank(path):
                if q["id"] == qid:
                    return q
    return None


def route_question(question: str, *, cfg: dict, value: float, max_scan_bytes: int | None, rule: str,
                   quote_fn=None) -> tuple[dict, dict]:
    if quote_fn is None:
        from preflight.estimate import quote as quote_fn
    q = quote_fn(question, value=value, cfg=cfg)
    draft_bytes = (q.get("draft") or {}).get("bytes")
    c = choose(q["setups"], value=value, max_scan_bytes=max_scan_bytes, scan_bytes=draft_bytes, rule=rule,
               threshold=float(cfg["router"].get("threshold", 0.9)))
    return q, c


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pre-flight quote, router pick and scan check for one question.")
    ap.add_argument("question", nargs="?", help="question text (or use --id)")
    ap.add_argument("--id", help="a bank or unseen question id; its stored answer grades the run")
    ap.add_argument("--value", type=float, help="value of a right answer in $ (default: config)")
    ap.add_argument("--max-scan-mb", type=float, help="scan limit in MB (default: config router.max_scan_bytes)")
    ap.add_argument("--rule", choices=["value", "threshold"], help="router rule (default: config)")
    ap.add_argument("--run", action="store_true", help="run the picked setup on local DuckDB")
    ap.add_argument("--log", action="store_true", help="append the run to logs/runs.duckdb (graded only)")
    a = ap.parse_args(argv)

    cfg = load_config()
    rc = cfg["router"]
    value = a.value if a.value is not None else float(cfg.get("value_of_right_answer", 1.0))
    limit = int(a.max_scan_mb * 1e6) if a.max_scan_mb is not None else rc.get("max_scan_bytes")
    rule = a.rule or rc.get("rule", "value")
    qrow = None
    if a.id:
        qrow = find_question(a.id)
        if qrow is None:
            print(f"unknown question id {a.id}")
            return 2
    text = qrow["question"] if qrow else a.question
    if not text:
        ap.error("give a question or --id")

    q, c = route_question(text, cfg=cfg, value=value, max_scan_bytes=limit, rule=rule)
    print(f"Question: {text}")
    print(f"Router rule: {rule}; value of a right answer ${value:.2f}; scan limit "
          f"{'none' if limit is None else f'{limit / 1e6:,.0f} MB'}")
    for r in c["ranking"]:
        print(f"  {r['name']:<20} about {r['chance_right']:.0%} right, est. {fmt_usd(r['est_usd'] * 100)} / 100 q,"
              f" expected value {r['expected_value']:+.4f} $/q")
    if not c["blocked"]:
        print(c["scan"]["reason"])
    print(c["reason"])
    if c["blocked"] or not a.run:
        return 0

    from agent.llm import LLM
    from agent.run import BigQueryDryRun, DuckDBEngine, run_question
    pick = c["pick"]
    llm = LLM(cfg)
    qd = qrow or {"id": "adhoc", "question": text, "difficulty": "", "answer_type": None, "gold_answer": None}
    row = run_question(qd, pick["level"], llm=llm, engine=DuckDBEngine(), reasoning=pick["reasoning"], cfg=cfg,
                       dry_run=BigQueryDryRun(), max_scan_bytes=limit,
                       block_unchecked=rc.get("on_unchecked_scan", "block") == "block")
    tot = row["input_tokens"] + row["output_tokens"] + row["thinking_tokens"]
    graded = {True: "RIGHT", False: "wrong", None: "not graded (no stored answer)"}[row["correct"]]
    print(f"Ran {pick['name']}: {graded}; answer {str(row['answer'])[:80]}")
    print(f"  actual: {tot:,} tokens, est. {fmt_usd(row['est_cost_usd'])}, {row['llm_calls']} calls"
          + (f", scan {row['bytes_estimated'] / 1e6:,.0f} MB" if row["bytes_estimated"] is not None else ""))
    print(f"  predicted: {pick['total_tokens']:,} tokens, est. {fmt_usd(pick['est_usd'][0])} "
          f"(range {fmt_usd(pick['est_usd'][1])}-{fmt_usd(pick['est_usd'][2])})")
    if row["error"]:
        print(f"  error: {row['error'][:160]}")
    if row["bytes_estimated"] is not None:
        print("  " + scan_check(row["bytes_estimated"], limit, source="the real SQL")["reason"])
    if a.log and row["correct"] is not None:
        from meter.log import RunLog
        RunLog().append(row)
        print("  logged to logs/runs.duckdb")
    print(f"LLM calls today: {llm.calls_today()} / cap {llm.daily_cap}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
