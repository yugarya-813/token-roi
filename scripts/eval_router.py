"""Phase 8: test the router and the scan limit on logged runs (0 LLM calls).

    python scripts/eval_router.py

1. Predictions: bank questions get out-of-fold predictions (5-fold CV grouped by question, same features
   and settings as preflight/model.json), so no question picks its own setup with a model that saw it.
   Unseen questions (questions/unseen.csv) get the saved model's predictions.
2. Policies, each replayed on the logged run of the setup it picks: always L0 / L2 off / L3 on, the Phase 7
   threshold router, the value router (config router.rule), the value router + scan limit, and an oracle
   (cheapest setup that was actually right; an upper bound no real router can reach).
3. Sweeps: value of a right answer, and scan limits (with how well the draft SQL predicts a block).
4. Scan check (Phase 9): logged runs whose BigQuery dry run failed are dry-run again with the fixed
   DuckDB -> BigQuery translation (warehouse/translate.py; free, cached). The ones that still fail cannot be
   checked, and with config router.on_unchecked_scan: block the replay does not run them.
Writes the "Router" section of docs/results.md (between router markers) and docs/figures/router.png.
LLM calls: none (prompt token counts and draft SQL come from the Phase 6-7 caches).
Dollar figures are ESTIMATES (tokens x public paid price; scan $ x BigQuery on-demand price).
"""
from __future__ import annotations

import datetime as dt
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from common.config import load_config, resolve  # noqa: E402
from meter.log import load_prices  # noqa: E402
from preflight import model as M  # noqa: E402
from questions.check_gold import read_bank  # noqa: E402
from roi.verdict import fmt_usd  # noqa: E402
from router.policy import fmt_bytes, pick_index  # noqa: E402
from scripts.analyze import mcnemar, wilson  # noqa: E402

START, END = "<!-- router:start -->", "<!-- router:end -->"
VALUES = (0.01, 0.10, 1.00, 10.00)
SCAN_LIMITS = (100_000_000, 200_000_000, 300_000_000, 1_000_000_000)
TIB = 2 ** 40
ACTUAL = ["correct", "out_think", "input_total", "calls", "est_usd"]


# ---------------------------------------------------------------- predictions (caches only)

def recheck_scans(db: Path, model: str, dry_run) -> pd.DataFrame:
    """Logged runs whose SQL ran but whose dry run failed: dry run again with dry_run (the fixed translation).
    -> question_id, level, reasoning, old_error, recheck_bytes (None = still fails), recheck_error, correct."""
    import duckdb
    from agent import context as ctx
    cols = ["question_id", "level", "reasoning", "old_error", "recheck_bytes", "recheck_error", "correct"]
    if not Path(db).exists():
        return pd.DataFrame(columns=cols)
    with duckdb.connect(str(db), read_only=True) as con:
        rows = con.execute("""SELECT question_id, context_level, reasoning, dry_run_error, sql, correct FROM (
            SELECT * FROM runs WHERE model = ? AND target = 'duckdb' AND prompt_version = ?
            QUALIFY ROW_NUMBER() OVER (PARTITION BY question_id, context_level, reasoning
                                       ORDER BY created_at DESC) = 1)
            WHERE dry_run_error IS NOT NULL""", [model, ctx.PROMPT_VERSION]).fetchall()
    out = []
    for qid, lv, rs, err, sql, ok in rows:
        try:
            b, e = int(dry_run(sql)), None
        except Exception as ex:  # noqa: BLE001
            b, e = None, str(ex).split("prettyPrint=false:")[-1].strip().splitlines()[0][:200]
        out.append([qid, lv, bool(rs), err, b, e, int(bool(ok))])
    return pd.DataFrame(out, columns=cols)


def error_kind(err: str) -> str:
    """Short label for a BigQuery dry-run error (for the results table)."""
    import re
    m = re.search(r"argument types: ([A-Z0-9]+), ([A-Z0-9]+)", err or "")
    if m:
        pair = sorted({m.group(1), m.group(2)})
        return " vs ".join(pair) if len(pair) == 2 else pair[0]
    for k, label in (("FORMAT_DATE", "FORMAT_DATE arguments (strftime)"), ("date_part", "date_part not found"),
                     ("Correlated subqueries", "correlated subquery")):
        if k in (err or ""):
            return label
    return "other"


def predictions(cfg: dict, *, db=None, model_path=None, bank_path=None, unseen_path=None, llm=None,
                dry_run=None, scan_dry_run=None, n_boot: int = 0, log=print) -> tuple[pd.DataFrame, pd.DataFrame | None, dict]:
    """(bank out-of-fold predictions, unseen predictions or None, saved model). Each row: one question x setup
    with p, est_usd (predicted, per question) and actual_* from the logged run, actual_bytes (dry run of the
    run's SQL; for runs whose dry run failed, the re-check with the fixed translation), unchecked (the run's
    scan still cannot be checked) and draft_bytes (dry run of the question's draft SQL).
    dry_run: draft-SQL features (old translation, as the model was trained); scan_dry_run: the re-check."""
    from agent.llm import LLM
    from preflight.draft import make_draft
    from preflight.tokens import PromptTokens, cached_prompt_tokens
    name = cfg["models"][cfg["grid"]["model"]]
    fitted = M.load(Path(model_path or resolve("preflight/model.json")))
    bank = read_bank(bank_path) if bank_path else read_bank()
    up = Path(unseen_path or resolve("questions/unseen.csv"))
    unseen = read_bank(up) if up.exists() else []
    qs = {q["id"]: q["question"] for q in bank}
    us = {q["id"]: q["question"] for q in unseen}
    runs = M.load_runs(Path(db or resolve("logs/runs.duckdb")), name)
    llm = llm or LLM(cfg, log=lambda *a: None)
    if dry_run is None:
        from agent.run import BigQueryDryRun
        dry_run = BigQueryDryRun(translate=False)  # draft features as the pre-flight model was trained
    pt = PromptTokens(llm.count_tokens, offset=fitted.get("offset"))
    pt._base.update({k: int(v) for k, v in (fitted.get("base_tokens") or {}).items()})

    def bank_tokens(qid, text, lv):
        exact = cached_prompt_tokens(text, lv, cfg=cfg, cache_dir=llm.cache_dir)
        return exact if exact is not None else pt(text, lv)

    drafts = {qid: make_draft(t, llm, dry_run, cached_only=True) for qid, t in {**qs, **us}.items()}
    use_draft = bool(fitted["design"]["use_draft"])
    rows = M.build_rows(runs[runs["question_id"].isin(qs)], qs, bank_tokens, drafts)
    bpred = M.cross_validate(rows, M.fit_model, name, use_draft=use_draft, n_boot=n_boot)  # n_boot: p ranges
    upred = None
    urun = runs[runs["question_id"].isin(us)]
    if us and len(urun) == len(us) * len(M.SETUPS):
        urows = M.build_rows(urun, us, lambda qid, t, lv: pt(t, lv), drafts)
        upred = M.predict(fitted, urows, name).join(urows[ACTUAL].add_prefix("actual_"))
    elif us:
        log(f"unseen grid incomplete ({len(urun)} runs); unseen policies skipped")
    extra = runs[["question_id", "level", "reasoning", "bytes_estimated"]].rename(
        columns={"bytes_estimated": "actual_bytes"})
    if scan_dry_run is None:
        from agent.run import BigQueryDryRun
        scan_dry_run = BigQueryDryRun()
    rc = recheck_scans(Path(db or resolve("logs/runs.duckdb")), name, scan_dry_run)
    extra = extra.merge(rc[["question_id", "level", "reasoning", "recheck_bytes"]].assign(unchecked=lambda d:
                        d["recheck_bytes"].isna()), on=["question_id", "level", "reasoning"], how="left")
    extra["actual_bytes"] = extra["actual_bytes"].fillna(extra["recheck_bytes"])
    extra["unchecked"] = extra["unchecked"].fillna(False).astype(bool)
    extra = extra.drop(columns="recheck_bytes")
    dbytes = pd.DataFrame([{"question_id": k, "draft_bytes": (d or {}).get("bytes")} for k, d in drafts.items()])

    def attach(p):
        if p is None:
            return None
        out = p.merge(extra, on=["question_id", "level", "reasoning"], how="left").merge(
            dbytes, on="question_id", how="left")
        assert len(out) == len(p), "one logged run per question x setup expected"
        return out
    fitted = {**fitted, "_recheck": rc}
    return attach(bpred), attach(upred), fitted


# ---------------------------------------------------------------- policies

def _fixed(pred: pd.DataFrame, level: str, reasoning: bool) -> pd.DataFrame:
    return pred[(pred["level"] == level) & (pred["reasoning"] == reasoning)].copy()


def _routed(pred: pd.DataFrame, *, rule: str, value: float, threshold: float) -> pd.DataFrame:
    picks = []
    for _, g in pred.groupby("question_id", sort=True):
        g = g.reset_index(drop=True)
        i = pick_index(g["p"].tolist(), g["est_usd"].tolist(), value=value, rule=rule, threshold=threshold)
        picks.append(g.iloc[i])
    return pd.DataFrame(picks).reset_index(drop=True)


def apply_scan_limit(picked: pd.DataFrame, limit: int | None, block_unchecked: bool = True) -> pd.DataFrame:
    """Pre-flight block: the draft SQL's dry run is over the limit -> the question is not run (no answer, no
    run cost). Run-time block: the real SQL's dry run is over the limit, or (block_unchecked) its scan could not
    be checked -> the query is not run (graded wrong; its token cost is kept, a slight over-count, since the
    answer call would not happen)."""
    f = picked.copy()
    f["blocked"] = ""
    if limit is None:
        return f
    unchecked = f["unchecked"].fillna(False).astype(bool) if "unchecked" in f else pd.Series(False, index=f.index)
    pre = f["draft_bytes"].fillna(0) > limit
    run = ~pre & ((f["actual_bytes"].fillna(0) > limit) | (unchecked & block_unchecked))
    f.loc[pre, "blocked"] = "pre-flight"
    f.loc[run, "blocked"] = "run time"
    f.loc[pre | run, "actual_correct"] = 0
    f.loc[pre, "actual_est_usd"] = 0.0
    f.loc[pre | run, "actual_bytes"] = 0
    return f


def oracle(pred: pd.DataFrame) -> pd.DataFrame:
    picks = []
    for _, g in pred.groupby("question_id", sort=True):
        ok = g[g["actual_correct"] == 1]
        picks.append((ok if len(ok) else g).sort_values("actual_est_usd").iloc[0])
    return pd.DataFrame(picks).reset_index(drop=True)


def policy_frames(pred: pd.DataFrame, *, value: float, limit: int | None, threshold: float) -> dict[str, tuple]:
    """name -> (frame, pays pre-flight overhead)."""
    lim = f"scan limit {fmt_bytes(limit)}" if limit else "no scan limit"
    value_pick = _routed(pred, rule="value", value=value, threshold=threshold)
    return {
        "Always L0 reasoning off": (_fixed(pred, "L0", False), False),
        "Always L2 reasoning off": (_fixed(pred, "L2", False), False),
        "Always L3 reasoning on": (_fixed(pred, "L3", True), False),
        f"Threshold router ({threshold:.0%})": (_routed(pred, rule="threshold", value=value, threshold=threshold),
                                                True),
        f"Value router (${value:.2f})": (value_pick, True),
        f"Value router (${value:.2f}) + {lim}": (apply_scan_limit(value_pick, limit), True),
        "Oracle (upper bound)": (oracle(pred), False),
    }


def paired(a: pd.DataFrame, b: pd.DataFrame) -> dict:
    """b vs a, question by question: gained = b right where a was wrong."""
    x = a.set_index("question_id")["actual_correct"].astype(bool)
    y = b.set_index("question_id")["actual_correct"].astype(bool)
    j = pd.concat([x.rename("a"), y.rename("b")], axis=1, join="inner")
    lost, gained = int((j["a"] & ~j["b"]).sum()), int((~j["a"] & j["b"]).sum())
    return {"lost": lost, "gained": gained, "p": mcnemar(lost, gained)}


def summarize(frames: dict[str, tuple], *, overhead_usd: float, scan_price_per_tib: float) -> list[dict]:
    base_l3 = frames["Always L3 reasoning on"][0]
    base_l2 = frames["Always L2 reasoning off"][0]
    out = []
    for name, (f, pays) in frames.items():
        n = len(f)
        k = int(f["actual_correct"].sum())
        lo, hi = wilson(k, n)
        run_usd = float(f["actual_est_usd"].sum())
        over = overhead_usd * n if pays else 0.0
        scan_b = float(f["actual_bytes"].fillna(0).sum())
        scan_usd = scan_b / TIB * scan_price_per_tib
        picks = Counter(M.setup_name(r["level"], bool(r["reasoning"])) for _, r in f.iterrows()
                        if not r.get("blocked"))
        blocked = Counter(b for b in f.get("blocked", pd.Series(dtype=str)) if b)
        out.append({
            "policy": name, "n": n, "right": k, "lo": lo, "hi": hi,
            "usd_100": run_usd / n * 100 if n else 0.0,
            "usd_pre_100": (run_usd + over) / n * 100 if n else 0.0,
            "usd_all_100": (run_usd + over + scan_usd) / n * 100 if n else 0.0,
            "scan_mb": scan_b / n / 1e6 if n else 0.0,
            "picks": dict(picks.most_common()), "blocked": dict(blocked), "pays_preflight": pays,
            "vs_l3": paired(base_l3, f), "vs_l2": paired(base_l2, f), "frame": f,
        })
    return out


def value_sweep(pred, *, values, limit, threshold, overhead_usd) -> list[dict]:
    rows = []
    for v in values:
        f = apply_scan_limit(_routed(pred, rule="value", value=v, threshold=threshold), limit)
        n, k = len(f), int(f["actual_correct"].sum())
        picks = Counter(M.setup_name(r["level"], bool(r["reasoning"])) for _, r in f.iterrows())
        rows.append({"value": v, "n": n, "right": k,
                     "usd_pre_100": (float(f["actual_est_usd"].sum()) + overhead_usd * n) / n * 100,
                     "picks": dict(picks.most_common())})
    return rows


def scan_sweep(pred: pd.DataFrame, limits) -> list[dict]:
    """Every logged run (all setups): what each limit would block, and whether the draft predicted it."""
    a = pred["actual_bytes"].fillna(0)
    d = pred["draft_bytes"].fillna(0)
    rows = []
    for lim in limits:
        over, dover = a > lim, d > lim
        rows.append({"limit": lim, "runs": int(len(pred)), "over": int(over.sum()),
                     "right_lost": int(pred.loc[over, "actual_correct"].sum()),
                     "mb_saved": float(a[over].sum() / 1e6),
                     "questions_preflight": int(pred.loc[dover, "question_id"].nunique()),
                     "caught": int((over & dover).sum()), "missed": int((over & ~dover).sum()),
                     "false_alarm": int((~over & dover).sum())})
    return rows


# ---------------------------------------------------------------- words

def _p(p: float) -> str:
    return f"{p:.2g}"


def conclusion(pol: list[dict], label: str) -> str:
    by = {p["policy"]: p for p in pol}
    r = next(p for p in pol if p["policy"].startswith("Value router") and "+" in p["policy"])
    l3, l2 = by["Always L3 reasoning on"], by["Always L2 reasoning off"]

    def versus(base, key, base_name):
        d = r["right"] - base["right"]
        pr = r[key]
        cost = r["usd_pre_100"] - base["usd_100"]
        noise = pr["p"] >= 0.05
        right = ("the same number of right answers" if d == 0 else
                 f"{abs(d)} {'more' if d > 0 else 'fewer'} right answer{'s' if abs(d) != 1 else ''}"
                 + (" (within noise" if noise else " (a real difference") + f", McNemar p = {_p(pr['p'])})")
        money = (f"est. {fmt_usd(abs(cost))} {'less' if cost < 0 else 'more'} per 100 questions"
                 if abs(cost) >= 0.005 else "about the same est. cost")
        return f"vs {base_name}: {right}, {money}"
    return (f"**{label}: the value router (with pre-flight cost) {versus(l3, 'vs_l3', 'always L3 reasoning on')}; "
            f"{versus(l2, 'vs_l2', 'always L2 reasoning off')}.**")


def why_sentence(pred: pd.DataFrame, pol: list[dict], value: float) -> str:
    """Why the value router pays more without more right answers (only said when that is what happened)."""
    by = {p["policy"]: p for p in pol}
    r = next(p for p in pol if p["policy"].startswith("Value router") and "+" in p["policy"])
    l2 = by["Always L2 reasoning off"]
    if not (r["right"] <= l2["right"] and r["usd_100"] > l2["usd_100"]):
        return ""
    cost = lambda lv, rs: float(pred[(pred["level"] == lv) & (pred["reasoning"] == rs)]["actual_est_usd"].mean())
    extra = cost("L2", True) - cost("L2", False)
    pts = extra / value * 100
    return (f"Why it pays more: at ${value:.2f} per right answer, one point of predicted accuracy is worth "
            f"{fmt_usd(value / 100)} per question. L2 reasoning on costs est. {fmt_usd(extra)} more per question than "
            f"L2 reasoning off, so a predicted gain of {pts:.1f} points already pays for it. The router upgrades on "
            f"predicted gains that small, which sit inside the model's uncertainty, and on these questions the "
            f"upgrades added cost but no right answers.")


def _picks(d: dict) -> str:
    return ", ".join(f"{k} {v}" for k, v in d.items()) or "-"


def _table(head, rows) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(r) + " |" for r in rows]


def policy_table(pol: list[dict]) -> list[str]:
    head = ["Policy", "Right", "95% range", "Est. $ / 100 q (runs)", "+ pre-flight", "+ scan", "MB scanned / q",
            "vs always L3 on (gained / lost, p)", "Setups picked"]
    rows = []
    for p in pol:
        rows.append([p["policy"], f"{p['right']}/{p['n']}", f"{p['lo']:.0%}-{p['hi']:.0%}",
                     f"est. {fmt_usd(p['usd_100'])}",
                     f"est. {fmt_usd(p['usd_pre_100'])}" if p["pays_preflight"] else "-",
                     f"est. {fmt_usd(p['usd_all_100'])}", f"{p['scan_mb']:.0f}",
                     "-" if p["policy"] == "Always L3 reasoning on" else
                     f"+{p['vs_l3']['gained']} / -{p['vs_l3']['lost']}, p = {_p(p['vs_l3']['p'])}",
                     _picks(p["picks"]) + (f"; blocked {_picks(p['blocked'])}" if p["blocked"] else "")])
    return _table(head, rows)


def chart(series: dict[str, list[dict]], path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7.2, 4.8), dpi=150)
    styles = [("o", "#2f6f9f"), ("s", "#d9822b")]
    for (label, pol), (mk, col) in zip(series.items(), styles):
        for p in pol:
            if p["policy"].startswith("Oracle") or (p["policy"].startswith("Value router") and "+" not in p["policy"]):
                continue  # oracle is hindsight; the plain value router is shown with its scan limit
            x, y = p["usd_pre_100"] if p["pays_preflight"] else p["usd_100"], 100 * p["right"] / p["n"]
            ax.plot(x, y, mk, color=col, markersize=6)
            short = (p["policy"].replace("Always ", "").replace("reasoning ", "").replace(" router", "")
                     .replace(" + scan limit 1.0 GB", " + 1 GB limit"))
            ax.annotate(short, (x, y), textcoords="offset points", xytext=(6, 3), fontsize=6.5, color=col)
        ax.plot([], [], mk, color=col, label=label)
    ax.set_xlabel("est. $ per 100 questions (routers include the pre-flight draft call)")
    ax.set_ylabel("right answers (%)")
    ax.set_title("Router vs fixed setups (estimates; no money was spent)", fontsize=10, loc="left")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, metadata={"Software": None})
    plt.close(fig)


def render(R: dict) -> str:
    L = [START, "## Router and scan limit (Phase 8)", "",
         f"Generated {R['date']} by `scripts/eval_router.py` from the logged runs and the pre-flight predictions "
         "(0 LLM calls). Code: `router/`. Each policy picks one setup per question; its outcome is that setup's "
         "logged run. Bank questions use out-of-fold predictions (the model never saw the question it routes); "
         "unseen questions use the saved model.", "",
         f"- **Value router** (default, `config.yaml` `router.rule: value`): per question, the setup with the highest "
         f"expected value, predicted chance right x value of a right answer (${R['value']:.2f}), minus the predicted estimated cost. "
         "This is the worth-it verdict's trade-off applied per question.",
         f"- **Threshold router** (Phase 7): the cheapest setup predicted at least {R['threshold']:.0%} right.",
         f"- **Scan limit** (default {fmt_bytes(R['limit'])}): a query whose free BigQuery dry run says it would scan "
         "more is not run. Before running, the router only knows the draft SQL's scan (one per question) and blocks "
         "the whole question; at run time the real SQL's dry run decides (`agent/run.py`, `max_scan_bytes`).",
         f"- **Pre-flight cost:** a router needs a quote first: 1 draft SQL call (about est. "
         f"{fmt_usd(R['overhead'])} per question) plus a token count. Fixed setups skip it. The \"+ pre-flight\" "
         "column adds it.",
         f"- **Scan $:** MB scanned x the BigQuery on-demand price (${R['scan_price']:.2f} per TiB, marked unconfirmed in "
         "`meter/prices.yaml`), ignoring the free 1 TiB a month. The runs read local DuckDB; the bytes are dry-run "
         "estimates of the same SQL on BigQuery. Runs with no estimate (declined or failed SQL) count as 0.",
         "- **Oracle:** the cheapest setup that was actually right for each question. Only hindsight can do this; "
         "it shows how much room a router has.", ""]
    for label, key in (("Bank, 100 questions (out-of-fold)", "bank"), ("Unseen, 20 questions", "unseen")):
        if not R.get(key):
            continue
        L += [f"### {label}", "", *policy_table(R[key]), "", conclusion(R[key], label.split(",")[0]), ""]
        if key == "bank" and R.get("why"):
            L += [R["why"], ""]
    L += ["![Router vs fixed setups](figures/router.png)", ""]
    L += ["### Value of a right answer", "",
          "What the value router picks when a right answer is worth more or less (bank, out-of-fold, with the "
          "scan limit and pre-flight cost).", "",
          *_table(["Value of a right answer", "Right", "Est. $ / 100 q (+ pre-flight)", "Setups picked"],
                  [[f"${s['value']:.2f}", f"{s['right']}/{s['n']}", f"est. {fmt_usd(s['usd_pre_100'])}",
                    _picks(s["picks"])] for s in R["value_sweep"]]), ""]
    sc = R["scan_sweep"]
    L += ["### Scan limits", "",
          f"All {sc[0]['runs']} logged runs (bank and unseen, every setup). \"Over\" = the run's SQL would scan more than "
          "the limit (BigQuery dry run). The draft columns check the pre-flight scan estimate (the draft SQL, one per "
          "question) against those runs: caught = both over; missed = only the real SQL over; false alarm = only the "
          "draft over.", "",
          *_table(["Limit", "Runs over", "Right answers lost", "MB not scanned", "Questions blocked pre-flight",
                   "Draft caught", "Draft missed", "Draft false alarm"],
                  [[fmt_bytes(s["limit"]), str(s["over"]), str(s["right_lost"]), f"{s['mb_saved']:,.0f}",
                    str(s["questions_preflight"]), str(s["caught"]), str(s["missed"]), str(s["false_alarm"])]
                   for s in sc]), "",
          f"The largest logged scan is {fmt_bytes(R['max_scan'])}, so the {fmt_bytes(R['limit'])} default never blocks "
          "on this data; it is a guard against a runaway query on a bigger warehouse.", "",
          *scan_check_lines(R),
          "### Limits", "",
          "- Replayed on logged runs: each setup ran once per question, so a router's outcome is that one run.",
          "- Run-time blocks keep the logged token cost (the answer call would not happen), a small over-count.",
          "- 100 bank and 20 unseen questions, one model, fake data; differences of a few right answers are within "
          "noise (see the McNemar p).",
          END]
    return "\n".join(L)


def recheck_summary(rc: pd.DataFrame) -> dict:
    if rc is None or not len(rc):
        return {"before": 0, "fixed": 0, "still": 0, "right_still": 0, "kinds": []}
    rc = rc.assign(kind=rc["old_error"].map(error_kind), ok=rc["recheck_bytes"].notna())
    kinds = [{"kind": k, "before": int(len(g)), "fixed": int(g["ok"].sum()), "still": int((~g["ok"]).sum())}
             for k, g in rc.groupby("kind")]
    kinds.sort(key=lambda d: (-d["before"], d["kind"]))
    still = rc[~rc["ok"]]
    return {"before": int(len(rc)), "fixed": int(rc["ok"].sum()), "still": int(len(still)),
            "right_still": int(still["correct"].sum()),
            "still_errors": sorted(set(still["recheck_error"].map(error_kind))), "kinds": kinds}


def scan_check_lines(R: dict) -> list[str]:
    s, df = R.get("recheck"), R.get("dry_fail")
    if not s or not s["before"]:
        return []
    total = df[1] if df else None
    of = f" of {total}" if total else ""
    lines = ["### Scan check when the dry run fails (Phase 9)", "",
             f"Before Phase 9 the scan limit failed open: {s['before']}{of} logged runs ran SQL whose BigQuery dry run "
             "was rejected, so the limit could not check them and let them run. The cause was the DuckDB -> BigQuery "
             "translation (plain sqlglot), not the queries. `warehouse/translate.py` now fixes the common cases, and a "
             "query whose scan still cannot be checked is not run (`config.yaml` `router.on_unchecked_scan: block`). "
             "The same logged SQL, dry-run again with the fixed translation:", "",
             *_table(["Dry-run error before", "Runs", "Now checked", "Still fails"],
                     [[k["kind"], str(k["before"]), str(k["fixed"]), str(k["still"])] for k in s["kinds"]]
                     + [["**All**", f"**{s['before']}**", f"**{s['fixed']}**", f"**{s['still']}**"]]), ""]
    if s["still"]:
        one = s["still"] == 1
        lines += [f"{s['still']} run{'' if one else 's'} still cannot be checked "
                  f"({', '.join(s['still_errors'])}: BigQuery itself does not support the query, so no translation "
                  f"fixes it). With the scan limit on, {'it is' if one else 'they are'} not run. "
                  + (("It gave a right answer when it ran" if s["right_still"] else "It was wrong anyway when it ran")
                     if one else f"{s['right_still']} of them gave a right answer when they ran")
                  + ": that is the cost of failing closed."]
        hit = [(lab, p) for lab, key in (("bank", "bank"), ("unseen", "unseen")) for p in (R.get(key) or [])
               if "scan limit" in p["policy"] and p["blocked"].get("run time")]
        for lab, p in hit:
            k = p["blocked"]["run time"]
            lines[-1] += (f" The value router picks such a run for {k} {lab} question{'s' if k != 1 else ''}, so the "
                          f"\"+ scan limit\" row above has {p['right']}/{p['n']} where the plain value router has "
                          f"{next(q['right'] for q in R[lab] if q['policy'].startswith('Value router') and 'scan' not in q['policy'])}"
                          f"/{p['n']}.")
        lines += [""]
    lines += ["The pre-flight model keeps the old translation for its draft-SQL features, because it was trained "
              "on them; only the scan check uses the new one.", ""]
    return lines


def write_section(md_path: Path, section: str) -> None:
    text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
    if START in text and END in text:
        head, rest = text.split(START, 1)
        text = head + section + rest.split(END, 1)[1]
    else:
        text = text.rstrip("\n") + "\n\n" + section + "\n"
    md_path.write_text(text, encoding="utf-8")


# ---------------------------------------------------------------- main

def evaluate(bank_pred: pd.DataFrame, unseen_pred: pd.DataFrame | None, *, value: float, limit: int | None,
             threshold: float, overhead_usd: float, scan_price: float) -> dict:
    kw = dict(overhead_usd=overhead_usd, scan_price_per_tib=scan_price)
    R = {"value": value, "limit": limit, "threshold": threshold, "overhead": overhead_usd, "scan_price": scan_price,
         "bank": summarize(policy_frames(bank_pred, value=value, limit=limit, threshold=threshold), **kw),
         "unseen": summarize(policy_frames(unseen_pred, value=value, limit=limit, threshold=threshold), **kw)
         if unseen_pred is not None else None,
         "value_sweep": value_sweep(bank_pred, values=VALUES, limit=limit, threshold=threshold,
                                    overhead_usd=overhead_usd)}
    R["why"] = why_sentence(bank_pred, R["bank"], value)
    allp = pd.concat([p for p in (bank_pred, unseen_pred) if p is not None], ignore_index=True)
    R["scan_sweep"] = scan_sweep(allp, sorted(set(SCAN_LIMITS) | ({limit} if limit else set())))
    R["max_scan"] = float(allp["actual_bytes"].max())
    return R


def dry_run_failures(db: Path, model: str) -> tuple[int, int] | None:
    """(runs whose SQL ran but whose logged BigQuery dry run failed, all runs)."""
    import duckdb
    from agent import context as ctx
    if not db.exists():
        return None
    with duckdb.connect(str(db), read_only=True) as con:
        r = con.execute("""SELECT count(*) FILTER (WHERE dry_run_error IS NOT NULL), count(*) FROM (
            SELECT dry_run_error FROM runs WHERE model = ? AND target = 'duckdb' AND prompt_version = ?
            QUALIFY ROW_NUMBER() OVER (PARTITION BY question_id, context_level, reasoning
                                       ORDER BY created_at DESC) = 1)""", [model, ctx.PROMPT_VERSION]).fetchone()
    return (int(r[0]), int(r[1])) if r and r[1] else None


def run(cfg=None, *, out_md=None, fig=None, preds=None, log=print, **kw) -> dict:
    cfg = cfg or load_config()
    rc = cfg["router"]
    bank_pred, unseen_pred, fitted = preds or predictions(cfg, log=log, **kw)
    R = evaluate(bank_pred, unseen_pred, value=float(cfg.get("value_of_right_answer", 1.0)),
                 limit=rc.get("max_scan_bytes"), threshold=float(rc.get("threshold", 0.9)),
                 overhead_usd=float(fitted.get("draft_cost_usd", 0.0)),
                 scan_price=float(load_prices()["bigquery"]["on_demand_per_tib"]))
    R["date"] = dt.date.today().isoformat()
    R["dry_fail"] = dry_run_failures(Path(kw.get("db") or resolve("logs/runs.duckdb")),
                                     cfg["models"][cfg["grid"]["model"]])
    R["recheck"] = recheck_summary(fitted.get("_recheck"))
    chart({"bank (out-of-fold)": R["bank"], **({"unseen": R["unseen"]} if R["unseen"] else {})},
          Path(fig or resolve("docs/figures/router.png")))
    write_section(Path(out_md or resolve("docs/results.md")), render(R))
    for key in ("bank", "unseen"):
        if R[key]:
            log(conclusion(R[key], key).replace("**", ""))
    return R


def main() -> int:
    if resolve("logs/grid.lock").exists():
        print("grid is running (logs/grid.lock); try again after it stops")
        return 1
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
