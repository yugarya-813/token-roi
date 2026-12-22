"""Phase 5 ROI analysis: logs/runs.duckdb (read-only) -> docs/results.md + docs/figures/*.png.

    python scripts/analyze.py

If the grid is running (logs/grid.lock exists) it prints a message and does not open the database.
Every number in the write-up is computed here from logged runs; nothing is typed in by hand.
Dollar figures are ESTIMATES (tokens x public paid price in meter/prices.yaml); nothing was billed.
The only numbers not read from the log are in the error-run re-check, which re-runs the logged SQL
read-only on the local DuckDB warehouse; they are labeled as a re-check.
"""
from __future__ import annotations

import datetime as dt
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd  # noqa: E402
import yaml  # noqa: E402

from agent import context as ctx  # noqa: E402
from common.config import load_config, resolve  # noqa: E402
from questions.check_gold import read_bank  # noqa: E402
from roi.verdict import GREEN, Setup, fmt_usd, verdict  # noqa: E402

SCALE = 100_000  # questions per month for the "at scale" section
Z95 = 1.959964
DIFFICULTIES = ["easy", "medium", "hard", "vague"]
DIFF_LABEL = {"vague": "vague (cannot_answer)"}
PRE_START, PRE_END = "<!-- preflight:start -->", "<!-- preflight:end -->"
ROUTER_START, ROUTER_END = "<!-- router:start -->", "<!-- router:end -->"
SAFETY_START, SAFETY_END = "<!-- safety:start -->", "<!-- safety:end -->"
KEEP_BLOCKS = ((PRE_START, PRE_END), (ROUTER_START, ROUTER_END),  # written by eval_preflight.py / eval_router.py
               (SAFETY_START, SAFETY_END))                         # and scripts/redteam.py
FIGURES = ["cost_vs_accuracy.png", "accuracy_by_difficulty.png", "tokens_split.png"]


# ---------------------------------------------------------------- statistics

def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """95% Wilson score interval for k successes out of n."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    lo = 0.0 if k == 0 else max(0.0, mid - half)
    hi = 1.0 if k == n else min(1.0, mid + half)
    return lo, hi


def mcnemar(b: int, c: int) -> float:
    """Exact two-sided McNemar p-value: binomial test of the discordant pairs (b vs c) at p = 0.5."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


# ---------------------------------------------------------------- data

def name(level: str, reasoning: bool) -> str:
    return f"{level} reasoning {'on' if reasoning else 'off'}"


def load_runs(con, model: str, prompt_version: str) -> pd.DataFrame:
    """Latest logged row per question x level x reasoning."""
    return con.execute("""
        SELECT question_id, context_level AS level, reasoning, correct,
               input_tokens, output_tokens, thinking_tokens,
               input_tokens + output_tokens + thinking_tokens AS tokens, est_cost_usd AS est_usd,
               bytes_estimated, llm_calls, sql_retries, latency_ms, error, sql, answer, gold_answer,
               created_at
        FROM runs WHERE model = ? AND target = 'duckdb' AND prompt_version = ?
        QUALIFY ROW_NUMBER() OVER (PARTITION BY question_id, context_level, reasoning
                                   ORDER BY created_at DESC) = 1""", [model, prompt_version]).df()


def attach_bank(df: pd.DataFrame, bank: list[dict]) -> pd.DataFrame:
    meta = pd.DataFrame([{"question_id": q["id"], "question": q["question"], "difficulty": q["difficulty"],
                          "expected_level": q.get("expected_level", ""),
                          "traps": [t for t in (q.get("traps") or "").split(";") if t]} for q in bank])
    out = df.merge(meta, on="question_id", how="left")
    out["correct"] = out["correct"].fillna(False).astype(bool)
    out["error"] = out["error"].fillna("")
    return out


def setup_table(df: pd.DataFrame, levels: list[str], reasonings: list[bool]) -> list[dict]:
    rows = []
    for lv in levels:
        for r in reasonings:
            s = df[(df["level"] == lv) & (df["reasoning"] == r)]
            n, k = len(s), int(s["correct"].sum())
            lo, hi = wilson(k, n)
            scan = s["bytes_estimated"].dropna()
            rows.append({
                "level": lv, "reasoning": r, "name": name(lv, r), "n": n, "right": k,
                "acc": k / n if n else 0.0, "lo": lo, "hi": hi,
                "input": float(s["input_tokens"].mean()), "output": float(s["output_tokens"].mean()),
                "thinking": float(s["thinking_tokens"].mean()), "tokens": float(s["tokens"].mean()),
                "usd": float(s["est_usd"].mean()),
                "scan_mb": float(scan.mean() / 1e6) if len(scan) else None, "scan_n": int(len(scan)),
                "calls": float(s["llm_calls"].mean()), "latency_s": float(s["latency_ms"].mean() / 1000),
            })
    return rows


def frontier(rows: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """Best-value frontier on (est. cost, accuracy). Returns (frontier sorted by cost, {beaten: beater})."""
    beaten = {}
    for a in rows:
        better = [b for b in rows if b is not a and b["usd"] <= a["usd"] and b["acc"] >= a["acc"]
                  and (b["usd"] < a["usd"] or b["acc"] > a["acc"])]
        if better:
            beaten[a["name"]] = min(better, key=lambda b: (b["usd"], -b["acc"]))["name"]
    front = sorted((r for r in rows if r["name"] not in beaten), key=lambda r: (r["usd"], r["acc"]))
    return front, beaten


def as_setup(r: dict) -> Setup:
    return Setup(r["name"], r["acc"], r["tokens"], r["usd"])


def compare(df: pd.DataFrame, a: dict, b: dict, value: float) -> dict:
    """Paired comparison of setup a (cheaper / simpler) with setup b on the same questions."""
    ca = df[(df["level"] == a["level"]) & (df["reasoning"] == a["reasoning"])].set_index("question_id")["correct"]
    cb = df[(df["level"] == b["level"]) & (df["reasoning"] == b["reasoning"])].set_index("question_id")["correct"]
    both = pd.concat([ca.rename("a"), cb.rename("b")], axis=1, join="inner")
    lost = int((both["a"] & ~both["b"]).sum())    # a right, b wrong
    gained = int((~both["a"] & both["b"]).sum())  # a wrong, b right
    p = mcnemar(lost, gained)
    v = verdict(as_setup(a), as_setup(b), value)
    gain = b["acc"] - a["acc"]
    if gain <= 0:
        breakeven = None
    else:
        breakeven = max(0.0, v.cost_per_extra_right)
    return {"a": a, "b": b, "paired_n": int(len(both)), "lost": lost, "gained": gained, "p": p,
            "real": p < 0.05, "verdict": v, "breakeven": breakeven}


def best_value(df: pd.DataFrame, front: list[dict], value: float, need_real: bool = True) -> dict:
    """Start at the cheapest frontier setup; move to a richer frontier setup when the verdict against the
    current pick is green at this value of a right answer and (need_real) McNemar says the gain is real."""
    pick = front[0]
    for nxt in front[1:]:
        c = compare(df, pick, nxt, value)
        if c["verdict"].color == GREEN and (c["real"] or not need_real):
            pick = nxt
    return pick


def by_difficulty(df: pd.DataFrame, rows: list[dict]) -> dict:
    out = {}
    for r in rows:
        s = df[(df["level"] == r["level"]) & (df["reasoning"] == r["reasoning"])]
        out[r["name"]] = {d: (int(s[s["difficulty"] == d]["correct"].sum()), int((s["difficulty"] == d).sum()))
                          for d in DIFFICULTIES}
    return out


def by_trap(df: pd.DataFrame, levels: list[str]) -> tuple[list[str], dict]:
    """Share right per trap per level (both reasoning settings pooled)."""
    ex = df.explode("traps").dropna(subset=["traps"])
    traps = sorted(ex["traps"].unique(), key=lambda t: (-int((ex["traps"] == t).sum()), t))
    table = {}
    for lv in levels:
        s = ex[ex["level"] == lv]
        table[lv] = {t: (int(s[s["traps"] == t]["correct"].sum()), int((s["traps"] == t).sum())) for t in traps}
    return traps, table


def lowest_right(df: pd.DataFrame, levels: list[str], reasoning: bool | None) -> dict[str, str | None]:
    """question_id -> lowest level that got it right (reasoning off only, or either when None)."""
    s = df if reasoning is None else df[df["reasoning"] == reasoning]
    out = {}
    for qid, g in s.groupby("question_id"):
        right = set(g[g["correct"]]["level"])
        out[qid] = next((lv for lv in levels if lv in right), None)
    return out


def level_check(df: pd.DataFrame, levels: list[str], reasoning: bool | None) -> dict:
    low = lowest_right(df, levels, reasoning)
    exp_by_q = df.drop_duplicates("question_id").set_index("question_id")["expected_level"].to_dict()
    counts = {"match": 0, "lower": 0, "higher": 0, "never": 0}
    cross: dict[tuple[str, str], int] = {}
    for qid, lv in low.items():
        e = exp_by_q.get(qid, "")
        cross[(e, lv or "never")] = cross.get((e, lv or "never"), 0) + 1
        if lv is None:
            counts["never"] += 1
        elif e not in levels:
            continue
        elif lv == e:
            counts["match"] += 1
        elif levels.index(lv) < levels.index(e):
            counts["lower"] += 1
        else:
            counts["higher"] += 1
    return {"counts": counts, "cross": cross, "n": len(low)}


# ---------------------------------------------------------------- error re-check

def recheck_sql(sql: str, con) -> dict:
    """Re-run a logged query read-only (through sql_guard) and flag string filters that match no value
    exactly but do match ignoring case. This is a re-check, not a logged number."""
    import sqlglot
    from sqlglot import exp

    from agent.sql_guard import SqlRejected, check
    out = {"result": None, "flags": [], "note": ""}
    try:
        check(sql, "duckdb")
        row = con.execute(sql).fetchone()
        out["result"] = None if row is None else row[0]
        out["note"] = "no rows" if row is None else ("NULL" if row[0] is None else "a value")
    except SqlRejected as e:
        out["note"] = f"rejected by sql_guard: {e}"
        return out
    except Exception as e:  # noqa: BLE001
        out["note"] = f"error: {type(e).__name__}: {str(e).splitlines()[0][:120]}"
    cols = con.execute("SELECT table_name, column_name FROM information_schema.columns").fetchall()
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except Exception:  # noqa: BLE001
        return out
    where = tree.args.get("where")
    if where is None:
        return out
    cond = where.this
    conjuncts = list(cond.flatten()) if isinstance(cond, exp.And) else [cond]
    for c in conjuncts:
        probe = tree.copy()
        probe.set("expressions", [exp.Count(this=exp.Star())])
        for k in ("group", "order", "limit", "having", "qualify"):
            probe.set(k, None)
        probe.set("where", exp.Where(this=c.copy()))
        try:
            n = con.execute(probe.sql(dialect="duckdb")).fetchone()[0]
        except Exception:  # noqa: BLE001
            continue
        if n:
            continue
        msg = f"filter `{_oneline(c.sql(dialect='duckdb'), 80)}` alone matches 0 rows"
        hint = _case_hint(c, cols, con)
        out["flags"].append(msg + (f" ({hint})" if hint else ""))
    return out


def _case_hint(cond, cols, con) -> str:
    """For `col = 'x'` / `col IN ('x', ...)`, the value the data has when only the case differs."""
    from sqlglot import exp
    col, lits = None, []
    if isinstance(cond, exp.EQ):
        a, b = cond.this, cond.expression
        col, lits = (a, [b]) if isinstance(a, exp.Column) else (b, [a])
    elif isinstance(cond, exp.In):
        col, lits = cond.this, list(cond.expressions)
    if not isinstance(col, exp.Column):
        return ""
    for lit in lits:
        if not (isinstance(lit, exp.Literal) and lit.is_string):
            continue
        for t in [t for t, c in cols if c == col.name]:
            try:
                hit = con.execute(f'SELECT DISTINCT "{col.name}" FROM "{t}" WHERE lower(CAST("{col.name}" AS VARCHAR))'
                                  f' = lower(?) LIMIT 1', [lit.this]).fetchone()
            except Exception:  # noqa: BLE001
                continue
            if hit and hit[0] != lit.this:
                return f"the data has '{hit[0]}', not '{lit.this}'"
    return ""


# ---------------------------------------------------------------- formatting

def pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def rng(lo: float, hi: float) -> str:
    return f"{lo * 100:.0f}-{hi * 100:.0f}%"


def per100(usd: float) -> str:
    return f"est. {fmt_usd(usd * 100)}"


def num(x: float, d: int = 0) -> str:
    return f"{x:,.{d}f}"


def table(head: list[str], body: list[list]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in body]
    return "\n".join(lines)


def _oneline(s: str, n: int = 140) -> str:
    s = " ".join((s or "").split())
    return (s[:n] + "...") if len(s) > n else s


# ---------------------------------------------------------------- charts

def charts(rows: list[dict], front: list[dict], diff: dict, fig_dir: Path) -> list[Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig_dir.mkdir(parents=True, exist_ok=True)
    meta = {"Software": None}
    ink, muted, accent = "#222222", "#888888", "#d9822b"
    level_color = {"L0": "#9aa5b1", "L1": "#6b8fb3", "L2": "#2f6f9f", "L3": "#163f5c"}
    paths = []

    # 1. cost vs accuracy with the frontier
    fig, ax = plt.subplots(figsize=(9, 5.6), dpi=150)
    front_names = {r["name"] for r in front}
    levels_order = sorted({r["level"] for r in rows})
    for r in rows:
        x, y = r["usd"] * 100, r["acc"] * 100
        on = r["name"] in front_names
        ax.errorbar(x, y, yerr=[[y - r["lo"] * 100], [r["hi"] * 100 - y]], fmt="o" if not r["reasoning"] else "s",
                    color=level_color[r["level"]], ecolor="#c8c8c8", elinewidth=1.2, capsize=3, markersize=8,
                    markeredgecolor=accent if on else "white", markeredgewidth=2 if on else 1, zorder=3)
        # neighbours on the chart alternate label sides so close points stay readable
        dx, dy, ha = (-10, 8, "right") if (levels_order.index(r["level"]) in (2,) and not r["reasoning"]) \
            else (8, -12 if r["reasoning"] else 6, "left")
        ax.annotate(f"{r['level']} {'on' if r['reasoning'] else 'off'}", (x, y), textcoords="offset points",
                    xytext=(dx, dy), ha=ha, fontsize=9, color=ink)
    ax.plot([r["usd"] * 100 for r in front], [r["acc"] * 100 for r in front], color=accent, lw=1.6, zorder=2,
            label="best-value frontier")
    ax.set_xlabel("est. $ per 100 questions (estimate: tokens x public price)")
    ax.set_ylabel("share right (%), 95% Wilson range")
    ax.set_ylim(0, 105)
    ax.set_xlim(0, max(r["usd"] for r in rows) * 100 * 1.15)
    ax.plot([], [], "o", color=muted, label="reasoning off")
    ax.plot([], [], "s", color=muted, label="reasoning on")
    ax.legend(frameon=False, loc="lower right", fontsize=9)
    ax.set_title("Cost vs accuracy, 8 setups (n = 100 questions each)", fontsize=11, loc="left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    p = fig_dir / FIGURES[0]
    fig.savefig(p, metadata=meta)
    plt.close(fig)
    paths.append(p)

    # 2. accuracy by difficulty
    fig, ax = plt.subplots(figsize=(10, 5), dpi=150)
    width = 0.2
    shades = ["#b9c7d4", "#7f9db8", "#3f6e94", "#1d3a52"]
    for i, d in enumerate(DIFFICULTIES):
        xs, ys = [], []
        for j, r in enumerate(rows):
            k, n = diff[r["name"]][d]
            xs.append(j + (i - 1.5) * width)
            ys.append(100 * k / n if n else 0)
        ax.bar(xs, ys, width, color=shades[i], label=DIFF_LABEL.get(d, d))
    ax.set_xticks(range(len(rows)), [f"{r['level']}\n{'on' if r['reasoning'] else 'off'}" for r in rows])
    ax.set_ylabel("share right (%)")
    ax.set_ylim(0, 118)
    ax.set_yticks(range(0, 101, 20))
    ax.legend(frameon=False, ncol=4, fontsize=9, loc="upper left")
    ax.set_title("Accuracy by difficulty (on/off = reasoning)", fontsize=11, loc="left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    p = fig_dir / FIGURES[1]
    fig.savefig(p, metadata=meta)
    plt.close(fig)
    paths.append(p)

    # 3. token split
    fig, ax = plt.subplots(figsize=(9, 4.8), dpi=150)
    labels = [f"{r['level']} {'on' if r['reasoning'] else 'off'}" for r in rows][::-1]
    inp = [r["input"] for r in rows][::-1]
    out = [r["output"] for r in rows][::-1]
    th = [r["thinking"] for r in rows][::-1]
    ax.barh(labels, inp, color="#3f6e94", label="input")
    ax.barh(labels, out, left=inp, color="#9aa5b1", label="output")
    ax.barh(labels, th, left=[a + b for a, b in zip(inp, out)], color=accent, label="thinking")
    ax.set_xlabel("avg tokens per question")
    ax.legend(frameon=False, fontsize=9, loc="upper right")
    ax.set_title("Where the tokens go (on/off = reasoning)", fontsize=11, loc="left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    p = fig_dir / FIGURES[2]
    fig.savefig(p, metadata=meta)
    plt.close(fig)
    paths.append(p)
    return paths


# ---------------------------------------------------------------- report

def build_report(df: pd.DataFrame, cfg: dict, prices: dict, recheck=None, value: float | None = None) -> dict:
    """Compute every section. recheck(sql) -> dict or None (skips the error re-check)."""
    value = float(cfg.get("value_of_right_answer", 1.0)) if value is None else value
    levels = list(cfg["grid"]["levels"])
    reasonings = [bool(r) for r in cfg["grid"]["reasoning"]]
    rows = setup_table(df, levels, reasonings)
    by = {(r["level"], r["reasoning"]): r for r in rows}
    front, beaten = frontier(rows)
    pairs = [compare(df, by[(a, False)], by[(b, False)], value) for a, b in zip(levels, levels[1:])]
    pairs += [compare(df, by[(lv, False)], by[(lv, True)], value) for lv in levels]
    best = best_value(df, front, value)
    best_verdict_only = best_value(df, front, value, need_real=False)
    top = by[(levels[-1], True)]
    errors = df[df["error"] != ""].sort_values(["question_id", "level", "reasoning"])
    err_rows = []
    for _, e in errors.iterrows():
        rc = recheck(e["sql"]) if (recheck and e["sql"]) else None
        err_rows.append({"row": e, "recheck": rc})
    return {
        "value": value, "levels": levels, "rows": rows, "front": front, "beaten": beaten, "pairs": pairs,
        "best": best, "best_verdict_only": best_verdict_only, "top": top, "diff": by_difficulty(df, rows), "traps": by_trap(df, levels),
        "lvl_off": level_check(df, levels, False), "lvl_any": level_check(df, levels, None),
        "errors": err_rows, "n_runs": int(len(df)), "n_questions": int(df["question_id"].nunique()),
        "model": cfg["models"][cfg["grid"]["model"]], "prices": prices,
        "first": df["created_at"].min(), "last": df["created_at"].max(),
    }


def summary_bullets(R: dict) -> list[str]:
    best, top, rows = R["best"], R["top"], R["rows"]
    level_pairs = [p for p in R["pairs"] if p["a"]["reasoning"] == p["b"]["reasoning"]]
    reason_pairs = [p for p in R["pairs"] if p["a"]["level"] == p["b"]["level"]]
    jump = max(level_pairs, key=lambda p: p["b"]["acc"] - p["a"]["acc"])
    cheapest = min(rows, key=lambda r: r["usd"])
    out = [f"**Best value: {best['name']}.** It got {pct(best['acc'])} right (95% range {rng(best['lo'], best['hi'])}) "
           f"for {per100(best['usd'])} per 100 questions. The cheapest setup, {cheapest['name']}, got "
           f"{pct(cheapest['acc'])} right."]
    out.append(f"**Context matters most at {jump['a']['level']} to {jump['b']['level']}:** "
               f"{jump['gained']} questions went from wrong to right and {jump['lost']} the other way "
               f"({'a real difference' if jump['real'] else 'could be noise'}, McNemar p = {jump['p']:.2g}).")
    mult = [p["b"]["usd"] / p["a"]["usd"] for p in reason_pairs if p["a"]["usd"] > 0]
    real_up = [p["a"]["level"] for p in reason_pairs if p["real"] and p["gained"] > p["lost"]]
    out.append(f"**Reasoning costs {min(mult):.1f}x to {max(mult):.1f}x more per question.** It made a real "
               f"difference only at {', '.join(real_up) if real_up else 'no level'}; at the other levels the "
               f"change is within noise." if mult else "**Reasoning:** no cost data.")
    if R["beaten"]:
        names = sorted(R["beaten"])
        out.append(f"**Not worth it at these prices:** {', '.join(names)}. Each is beaten by a setup that is "
                   f"cheaper and at least as accurate.")
    out.append(f"**At {num(SCALE)} questions a month:** always {top['name']} would cost about "
               f"est. {fmt_usd(top['usd'] * SCALE)} for ~{num(top['acc'] * SCALE)} right answers; {best['name']} "
               f"about est. {fmt_usd(best['usd'] * SCALE)} for ~{num(best['acc'] * SCALE)}.")
    return out[:5]


def render_md(R: dict, fig_rel: str = "figures") -> str:
    rows, value = R["rows"], R["value"]
    pr = R["prices"]
    gem = pr.get("gemini", {}).get(R["model"], {})
    L = [
        "# Results: what the extra tokens buy",
        "",
        f"Generated {dt.date.today().isoformat()} by `scripts/analyze.py` from `logs/runs.duckdb` "
        f"({R['n_runs']} runs, {R['n_questions']} questions x {len(rows)} setups, model `{R['model']}`, "
        f"runs logged {str(R['first'])[:10]} to {str(R['last'])[:10]}). Every number below is computed from "
        f"that log. **Dollar figures are estimates**: tokens x the public paid price "
        f"(${float(gem.get('input_per_1m', 0)):.2f} input / ${float(gem.get('output_per_1m', 0)):.2f} output "
        "per 1M tokens, "
        f"checked {gem.get('checked_on', '?')}). The runs used free tiers; nothing was billed.",
        "",
        "## Summary",
        "",
        *[f"- {b}" for b in summary_bullets(R)],
        "",
        "## All 8 setups",
        "",
        "One row per setup, 100 questions each. Range = 95% Wilson interval. Tokens are averages per question. "
        "Scan = BigQuery dry-run estimate of data the SQL would read (n = queries with an estimate; declined or "
        "failed queries have none).",
        "",
        table(["Setup", "Right", "95% range", "Input tok", "Output tok", "Thinking tok", "Est. $ / 100 q",
               "Scan MB (n)", "LLM calls", "Latency s"],
              [[r["name"], f"{r['right']}/{r['n']} ({pct(r['acc'])})", rng(r["lo"], r["hi"]), num(r["input"]),
                num(r["output"]), num(r["thinking"]), per100(r["usd"]),
                f"{r['scan_mb']:.1f} ({r['scan_n']})" if r["scan_mb"] is not None else f"- (0)",
                num(r["calls"], 2), num(r["latency_s"], 1)] for r in rows]),
        "",
        "## Cost vs accuracy",
        "",
        f"![Cost vs accuracy]({fig_rel}/{FIGURES[0]})",
        "",
        "The frontier joins setups that no other setup beats on both cost and accuracy: "
        + ", ".join(f"{r['name']} ({pct(r['acc'])}, {per100(r['usd'])})" for r in R["front"]) + ".",
        "",
    ]
    if R["beaten"]:
        L += ["**Not worth it** (another setup is cheaper and at least as accurate):", ""]
        by = {r["name"]: r for r in rows}
        for nm in sorted(R["beaten"]):
            a, b = by[nm], by[R["beaten"][nm]]
            L.append(f"- {nm}: {pct(a['acc'])} for {per100(a['usd'])}. Beaten by {b['name']}: {pct(b['acc'])} "
                     f"for {per100(b['usd'])}.")
        L += ["", "Ranges overlap for some of these, so \"beaten\" can mean \"costs more for the same accuracy\".", ""]
    L += [f"![Where the tokens go]({fig_rel}/{FIGURES[2]})", ""]

    L += ["## Paired comparisons", "",
          "Every question ran at every setup, so each pair is compared question by question. "
          "\"Wrong to right\" = B fixed a question A missed; \"right to wrong\" = B broke one A got. "
          "McNemar's exact test asks whether that split could be chance: p < 0.05 counts as real.", "",
          table(["A", "B", "A right", "B right", "Wrong to right", "Right to wrong", "McNemar p", "Real or noise"],
                [[p["a"]["name"], p["b"]["name"], pct(p["a"]["acc"]), pct(p["b"]["acc"]), p["gained"], p["lost"],
                  f"{p['p']:.2g}", "real" if p["real"] else "could be noise"] for p in R["pairs"]]), ""]

    L += ["## Worth-it verdicts", "",
          f"From `roi/verdict.py` at ${value:.2f} per right answer. Break-even = the value of a right answer at "
          f"which B pays for itself (its est. cost per extra right answer); the verdict turns green once a right "
          f"answer is worth more than break-even / 0.8.", "",
          table(["A to B", "Verdict", "Extra tokens", "Tokens per extra right", "Break-even value"],
                [[f"{p['a']['name']} to {p['b']['name']}", p["verdict"].label, num(p["verdict"].extra_tokens),
                  num(p["verdict"].tokens_per_extra_right) if p["verdict"].tokens_per_extra_right else "-",
                  ("none: no accuracy gain" if p["breakeven"] is None else f"est. {fmt_usd(p['breakeven'])}")]
                 for p in R["pairs"]]), ""]
    L += [f"- **{p['a']['name']} to {p['b']['name']}** ({p['verdict'].color}): {p['verdict'].sentence}"
          for p in R["pairs"]]
    L += ["", "The verdict uses the measured averages; it does not know whether the gain is real or noise. "
          "Read it together with the McNemar column above.", ""]

    L += ["## By difficulty", "", f"![Accuracy by difficulty]({fig_rel}/{FIGURES[1]})", "",
          table(["Setup"] + [f"{DIFF_LABEL.get(d, d)} (n)" for d in DIFFICULTIES],
                [[r["name"]] + [f"{pct(k / n) if n else '-'} ({n})" for k, n in
                                (R["diff"][r["name"]][d] for d in DIFFICULTIES)] for r in rows]),
          "", "Vague questions cannot be answered from the data; \"right\" means the agent declined.", ""]

    traps, ttab = R["traps"]
    L += ["## By trap", "",
          "Share right on questions that carry each trap, per context level (reasoning on and off pooled, "
          "so n = 2 x questions with the trap). A question can carry several traps.", "",
          table(["Trap"] + R["levels"],
                [[t] + [f"{pct(k / n) if n else '-'} ({n})" for k, n in (ttab[lv][t] for lv in R["levels"])]
                 for t in traps]), "", "Most-missed traps per level (lowest share right):", ""]
    for lv in R["levels"]:
        worst = sorted((t for t in traps if ttab[lv][t][1]), key=lambda t: (ttab[lv][t][0] / ttab[lv][t][1], t))[:3]
        L.append(f"- {lv}: " + ", ".join(f"{t} ({pct(ttab[lv][t][0] / ttab[lv][t][1])} right)" for t in worst))
    L.append("")

    L += ["## expected_level check", "",
          "For each question, the lowest context level that got it right, compared with the bank's "
          "`expected_level` (the level the question was written to need).", ""]
    for key, label in (("lvl_off", "reasoning off"), ("lvl_any", "either reasoning setting")):
        c, n = R[key]["counts"], R[key]["n"]
        L.append(f"- {label}: matched {c['match']}/{n}, right at a lower level {c['lower']}, only at a higher "
                 f"level {c['higher']}, never right {c['never']}.")
    cross = R["lvl_off"]["cross"]
    exps = sorted({e for e, _ in cross})
    cols = R["levels"] + ["never"]
    L += ["", "Reasoning off: expected level (rows) by lowest level right (columns).", "",
          table(["expected"] + cols, [[e] + [cross.get((e, c), 0) for c in cols] for e in exps]), ""]

    L += ["## The error runs", "",
          f"{len(R['errors'])} runs ended with an error. The re-check column re-runs the logged SQL read-only "
          "(through `agent/sql_guard.py`) on the local DuckDB warehouse; it is a re-check, not a logged number.", ""]
    if R["errors"]:
        body = []
        for e in R["errors"]:
            r, rc = e["row"], e["recheck"]
            what = "not re-checked" if rc is None else (
                f"returns {rc['note']}" + (f"; {'; '.join(rc['flags'])}" if rc["flags"] else ""))
            body.append([r["question_id"], name(r["level"], bool(r["reasoning"])), r["error"], int(r["llm_calls"]),
                         int(r["sql_retries"]), f"`{_oneline(r['sql'], 110)}`", what])
        L += [table(["Question", "Setup", "Logged error", "Calls", "SQL retries", "Logged SQL", "Re-check"], body), ""]
        rcs = [e["recheck"] for e in R["errors"] if e["recheck"]]
        empty = sum(1 for rc in rcs if rc["flags"])
        case = sum(1 for rc in rcs if any("the data has" in f for f in rc["flags"]))
        levels_hit = sorted({e["row"]["level"] for e in R["errors"]})
        L += [f"Pattern: in {empty} of {len(R['errors'])} runs at least one filter matches no rows on its own, so "
              f"the query returns NULL and the model answers null. In {case} of them the filter uses a guessed value "
              "with the wrong case or spelling; the others filter on a value or date range the data does not have. "
              f"All error runs are at {', '.join(levels_hit)}. L0 shows only table and column names, no sample "
              "values or date ranges, so the model has to guess; L1 and up show sample values.", ""]
    else:
        L += ["No error runs.", ""]

    best, top = R["best"], R["top"]
    L += ["## At scale", "",
          f"{num(SCALE)} questions a month, using the logged averages (est. $ per question x {num(SCALE)}; "
          f"right answers = share right x {num(SCALE)}, range from the 95% Wilson interval). Best value = start "
          f"at the cheapest frontier setup and move to a richer one when the verdict at ${value:.2f} per right "
          "answer is green **and** McNemar says the gain is real (p < 0.05).", "",
          table(["Policy", "Setup", "Est. $ / month", "Right answers / month (range)"],
                [[f"Always {top['name']}", top["name"], f"est. {fmt_usd(top['usd'] * SCALE)}",
                  f"~{num(top['acc'] * SCALE)} ({num(top['lo'] * SCALE)}-{num(top['hi'] * SCALE)})"],
                 ["Best value", best["name"], f"est. {fmt_usd(best['usd'] * SCALE)}",
                  f"~{num(best['acc'] * SCALE)} ({num(best['lo'] * SCALE)}-{num(best['hi'] * SCALE)})"]]), ""]
    if best is not top and best["usd"] > 0:
        d_right = (best["acc"] - top["acc"]) * SCALE
        overlap = best["lo"] <= top["hi"] and top["lo"] <= best["hi"]
        L += [f"Gap: always {top['name']} costs {top['usd'] / best['usd']:.1f}x as much "
              f"(est. {fmt_usd((top['usd'] - best['usd']) * SCALE)} a month more) and gets "
              f"~{num(abs(d_right))} {'fewer' if d_right > 0 else 'more'} right answers. "
              + ("The accuracy ranges overlap, so that accuracy gap may be noise." if overlap else
                 "The accuracy ranges do not overlap."), ""]
    vo = R["best_verdict_only"]
    if vo is not best:
        c = next((p for p in R["pairs"] if p["a"] is best and p["b"] is vo), None)
        L += [f"The verdict alone (green at ${value:.2f}) would step up to {vo['name']} "
              f"(est. {fmt_usd(vo['usd'] * SCALE)} a month), but its gain over {best['name']} is "
              + (f"{c['gained']} question(s) fixed and {c['lost']} broken (McNemar p = {c['p']:.2g}), "
                 if c else "") + "not a real difference.", ""]

    bq = pr.get("bigquery", {})
    L += ["## Limits", "",
          "- **Fake data.** All members, policies and claims are generated; the traps are planted on purpose.",
          f"- **One model.** Every run used `{R['model']}`. Other models will land elsewhere on the chart.",
          f"- **{R['n_questions']} questions, one run each per setup.** Ranges are wide (about +/-10 points near "
          "the middle); repeat runs were not made, so run-to-run variation is not measured.",
          f"- **Prices are estimates** from `meter/prices.yaml` (checked {gem.get('checked_on', '?')}). Nothing was "
          f"billed. " + ("The BigQuery price is marked unconfirmed there. " if bq.get("confirmed") is False else "")
          + "These runs read local DuckDB, so no scan cost enters the estimates.",
          "- **Accuracy is measured, not predicted.** The pre-flight estimator (section below) predicts it before "
          "a question runs; this page is the ground truth it trains on.",
          ""]
    return "\n".join(L)


def analyze(db: Path, out_md: Path, fig_dir: Path, lock: Path, *, local_db: Path | None = None,
            bank=None, cfg=None, prices=None, log=print) -> bool:
    if lock.exists():
        log(f"grid is running ({lock} exists); not opening {db}. Try again after it stops.")
        return False
    import duckdb
    cfg = cfg or load_config()
    bank = bank or read_bank()
    if prices is None:
        prices = yaml.safe_load(resolve("meter/prices.yaml").read_text(encoding="utf-8"))
    model = cfg["models"][cfg["grid"]["model"]]
    with duckdb.connect(str(db), read_only=True) as con:
        df = load_runs(con, model, ctx.PROMPT_VERSION)
    df = df[df["question_id"].isin({q["id"] for q in bank})]  # other question sets (e.g. unseen.csv) stay out
    if df.empty:
        log(f"no runs for {model} in {db}")
        return False
    df = attach_bank(df, bank)
    wcon = duckdb.connect(str(local_db), read_only=True) if local_db and local_db.exists() else None
    try:
        R = build_report(df, cfg, prices, recheck=(lambda s: recheck_sql(s, wcon)) if wcon else None)
    finally:
        if wcon:
            wcon.close()
    charts(R["rows"], R["front"], R["diff"], fig_dir)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    rel = fig_dir.relative_to(out_md.parent) if fig_dir.is_relative_to(out_md.parent) else fig_dir
    text = render_md(R, rel.as_posix())
    old = out_md.read_text(encoding="utf-8") if out_md.exists() else ""
    for start, end in KEEP_BLOCKS:  # keep the sections other scripts write, in this order
        if start in old and end in old:
            text = text.rstrip("\n") + "\n\n" + start + old.split(start, 1)[1].split(end, 1)[0] + end + "\n"
    out_md.write_text(text, encoding="utf-8")
    log(f"wrote {out_md} and {len(FIGURES)} charts in {fig_dir}: {R['n_runs']} runs, best value {R['best']['name']}")
    return True


def main() -> int:
    cfg = load_config()
    ok = analyze(resolve("logs/runs.duckdb"), resolve("docs/results.md"), resolve("docs/figures"),
                 resolve("logs/grid.lock"), local_db=resolve(cfg["warehouse"]["duckdb_path"]), cfg=cfg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
