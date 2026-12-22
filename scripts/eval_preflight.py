"""Phases 6-7: train the pre-flight estimator, test it, and write the results.

    python scripts/eval_preflight.py

1. Bank (questions/bank.csv): out-of-fold predictions with 5-fold cross-validation grouped by question
   (all 8 setups of a question stay in one fold). Baseline (per-setup averages) vs model, without and
   with the draft-SQL features. Draft features are kept only if they clear a rule fixed in advance.
2. Router test on the held-out folds: per question, the cheapest predicted setup with chance right >= 90%.
3. Unseen questions (questions/unseen.csv, never used in training): the final model, trained on all bank
   questions, predicts them; compared with their logged grid runs.
4. Saves preflight/model.json and writes the "Pre-flight estimator" section of docs/results.md
   (between the preflight markers) plus docs/figures/calibration.png.

Reads logs/runs.duckdb read-only. LLM requests: prompt token counts for unseen questions (1 countTokens
each, cached) and nothing else: bank prompt tokens and every draft SQL come from the LLM cache.
Dollar figures are ESTIMATES (tokens x public price in meter/prices.yaml).
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from common.config import load_config, resolve  # noqa: E402
from preflight import model as M  # noqa: E402
from questions.check_gold import read_bank  # noqa: E402
from roi.verdict import fmt_usd  # noqa: E402
from scripts.analyze import mcnemar, wilson  # noqa: E402

START, END = "<!-- preflight:start -->", "<!-- preflight:end -->"
THRESHOLD = 0.9
DRAFT_RULE = {"brier": 0.01, "token_mdae": 0.10}  # keep draft features if Brier drops >= 0.01 or token MdAE >= 10%
CHECK_IDS = ("Q001", "Q045", "Q093")  # bank questions used to learn the base + count join offset


# ---------------------------------------------------------------- pieces

def draft_decision(m_no: dict, m_draft: dict) -> tuple[bool, str]:
    db = m_no["brier"] - m_draft["brier"]
    dt_ = (m_no["out_think"]["mdae"] - m_draft["out_think"]["mdae"]) / m_no["out_think"]["mdae"]
    keep = db >= DRAFT_RULE["brier"] or dt_ >= DRAFT_RULE["token_mdae"]
    why = (f"Brier {m_no['brier']:.3f} -> {m_draft['brier']:.3f} ({db:+.3f} better), output+thinking token "
           f"median error {m_no['out_think']['mdae']:.0f} -> {m_draft['out_think']['mdae']:.0f} ({dt_:+.0%} better)")
    return keep, why


def policies(pred: pd.DataFrame, extra: dict[str, pd.DataFrame] | None = None) -> list[dict]:
    """Actual outcomes of each policy on the questions in pred (out-of-fold or unseen)."""
    def fixed(lv, r):
        return pred[(pred["level"] == lv) & (pred["reasoning"] == r)]
    out = [("Always L2 reasoning off", fixed("L2", False)), ("Always L3 reasoning on", fixed("L3", True))]
    out += list((extra or {}).items())
    rows = []
    for name, g in out:
        n, k, usd = len(g), int(g["actual_correct"].sum()), float(g["actual_est_usd"].sum())
        rows.append({"policy": name, "n": n, "right": k, "usd": usd, "usd_per_100": usd / n * 100 if n else 0,
                     "usd_per_right": usd / k if k else float("inf"), "frame": g})
    return rows


def paired(a: pd.DataFrame, b: pd.DataFrame) -> dict:
    x = a.set_index("question_id")["actual_correct"].astype(bool)
    y = b.set_index("question_id")["actual_correct"].astype(bool)
    j = pd.concat([x.rename("a"), y.rename("b")], axis=1, join="inner")
    lost, gained = int((j["a"] & ~j["b"]).sum()), int((~j["a"] & j["b"]).sum())
    return {"lost": lost, "gained": gained, "p": mcnemar(lost, gained)}


def router_sentence(pol: list[dict]) -> str:
    by = {p["policy"]: p for p in pol}
    r, l2 = by["Router (model)"], by["Always L2 reasoning off"]
    pr = paired(l2["frame"], r["frame"])
    cost = r["usd"] / l2["usd"] - 1 if l2["usd"] else 0.0
    d = r["right"] - l2["right"]
    noise = pr["p"] >= 0.05
    if d <= 0 and cost >= 0:
        gets = "the same number of right answers" if d == 0 else f"{abs(d)} fewer right answers"
        return (f"The router does not beat always L2 reasoning off: it costs {cost:+.0%} and gets {gets} "
                f"(McNemar p = {pr['p']:.2g}).")
    if d >= 0 and cost < 0:
        return (f"The router is cheaper than always L2 reasoning off ({cost:+.0%}) with {d} more right answers"
                + (" (within noise)." if noise and d else "."))
    return (f"The router costs {cost:+.0%} vs always L2 reasoning off for {d:+d} right answers"
            + (f"; that difference is within noise (McNemar p = {pr['p']:.2g})." if noise else
               f" (McNemar p = {pr['p']:.2g})."))


def calib_chart(series: dict[str, pd.DataFrame], path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(6.4, 6), dpi=150)
    ax.plot([0, 100], [0, 100], color="#bbbbbb", lw=1, ls="--", label="perfect calibration")
    styles = [("o", "#2f6f9f"), ("s", "#d9822b")]
    for (name, pred), (mk, col) in zip(series.items(), styles):
        for b in M.calibration(pred):
            lo, hi = wilson(b["right"], b["n"])
            y = 100 * b["right"] / b["n"]
            ax.errorbar(100 * b["mean_p"], y, yerr=[[y - 100 * lo], [100 * hi - y]], fmt=mk, color=col,
                        ecolor="#cccccc", capsize=2, markersize=4 + min(8, b["n"] ** 0.5 / 2))
            ax.annotate(str(b["n"]), (100 * b["mean_p"], y), textcoords="offset points", xytext=(6, -10),
                        fontsize=7, color=col)
        ax.plot([], [], mk, color=col, label=name)
    ax.set_xlim(0, 102)
    ax.set_ylim(0, 102)
    ax.set_xlabel("predicted chance right (%), bin average")
    ax.set_ylabel("actually right (%), 95% Wilson range")
    ax.set_title("Calibration: does \"80%\" mean right about 80% of the time?", fontsize=10, loc="left")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, metadata={"Software": None})
    plt.close(fig)


# ---------------------------------------------------------------- markdown

def _pct(x):
    return f"{x * 100:.0f}%"


def _md_table(head, body):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
                     + ["| " + " | ".join(str(c) for c in r) + " |" for r in body])


def _metric_rows(named: dict[str, dict]) -> list[list]:
    rows = []
    for name, m in named.items():
        rows.append([name, f"{m['brier']:.3f}", f"{m['out_think']['mdae']:,.0f} ({_pct(m['out_think']['mdape'])})",
                     _pct(m["out_think"]["coverage"]),
                     f"{m['input_total']['mdae']:,.0f} ({_pct(m['input_total']['mdape'])})",
                     f"est. {fmt_usd(m['est_usd']['mdae'] * 100)} ({_pct(m['est_usd']['mdape'])})",
                     _pct(m["est_usd"]["coverage"]), f"{m['calls']['mdae']:.2f}"])
    return rows


METRIC_HEAD = ["Predictor", "Brier", "Output+thinking tokens: median error (%)", "Inside 80% range",
               "Input tokens: median error (%)", "Est. $ per 100 q: median error (%)", "$ inside 80% range",
               "Calls: median error"]


def _policy_rows(pol):
    return [[p["policy"], f"{p['right']}/{p['n']} ({_pct(p['right'] / p['n']) if p['n'] else '-'})",
             f"est. {fmt_usd(p['usd_per_100'])}", f"est. {fmt_usd(p['usd_per_right'])}"] for p in pol]


POLICY_HEAD = ["Policy", "Right", "Est. $ per 100 questions", "Est. $ per right answer"]


def render(R: dict) -> str:
    L = [START, "## Pre-flight estimator (Phases 6-7)", "",
         "Predicts each setup's cost and chance of a right answer **before** running a question. Features are "
         "only what is known up front: the question text (length, dates and quarters, state names, words such as "
         "payout / members / open / top, how many tables it points to, words the schema does not know), the "
         "exact prompt tokens per level, and a cheap draft SQL with a free BigQuery dry run. Difficulty, traps, "
         "expected level and gold answers are never used. Code: `preflight/`; this section: "
         "`scripts/eval_preflight.py`.", "",
         f"- **Prompt tokens:** exact. Each level's prompt is fixed text plus the question, so tokens = base(level) "
         f"+ countTokens(question) {R['offset_note']}. A new question needs 1 countTokens request. Google's docs do "
         f"not say whether countTokens counts against the free daily request limit, so we count it against ours. "
         f"{R['unseen_token_check']}",
         f"- **Draft SQL:** {'kept' if R['use_draft'] else 'dropped'}. Rule fixed in advance: keep it only if Brier "
         f"improves by at least {DRAFT_RULE['brier']} or token median error by at least "
         f"{DRAFT_RULE['token_mdae']:.0%}. Measured: {R['draft_why']}. For a new question it costs 1 extra LLM call "
         f"(about est. {fmt_usd(R['draft_cost'])}) and a free dry run.",
         f"- **Models:** baseline = per-setup averages. Model = one L2 logistic regression for chance right and "
         f"ridge regressions on log tokens and on calls, tuned by inner cross-validation. Ranges: chance right = "
         f"10th-90th percentile of {M.N_BOOT} question-bootstrap refits; tokens and est. $ = 80% range from "
         f"out-of-fold errors per setup.", "",
         "### How good are the predictions? (bank, 100 questions, held-out folds)", "",
         f"5-fold cross-validation grouped by question: each question's 8 setups are predicted by a model that "
         f"never saw that question. Brier score = mean squared error of the chance-right prediction (0 is perfect; "
         f"always guessing the overall share right, {_pct(R['base_rate'])}, scores {R['brier_base']:.3f}).", "",
         _md_table(METRIC_HEAD, _metric_rows(R["cv_metrics"])), "",
         "![Calibration](figures/calibration.png)", "",
         "Calibration (held-out bank folds): "
         + "; ".join(f"predicted {_pct(b['mean_p'])} -> right {b['right']}/{b['n']}" for b in R["calib"]) + ".", "",
         "### Router test (held-out folds)", "",
         f"Per question, pick the cheapest setup (by predicted est. $) whose predicted chance right is at least "
         f"{_pct(THRESHOLD)}; if none qualifies, the highest predicted chance. Outcomes are the logged runs of the "
         f"picked setups.", "",
         _md_table(POLICY_HEAD, _policy_rows(R["cv_policies"])), "",
         f"Router picks: {R['cv_picks']}.", "",
         f"**{R['cv_sentence']}** On this bank one setup, L2 reasoning off, is right {R['l2_share']} of the time "
         "at nearly the lowest cost, so there is little room for a router to win; it can only lose by sending "
         "questions to pricier setups.", ""]
    if R["unseen"]:
        U = R["unseen"]
        L += ["### Unseen questions (the real new-question test)", "",
              f"{U['n_q']} new questions written after the grid (`questions/unseen.csv`; {U['gold_note']}), never "
              f"used in training or tuning. The final model, trained on all 100 bank questions, predicted them; "
              f"then the grid ran them ({U['n_runs']} runs).", "",
              _md_table(METRIC_HEAD, _metric_rows(U["metrics"])), "",
              "Calibration (unseen questions, also in the chart above): "
              + "; ".join(f"predicted {_pct(b['mean_p'])} -> right {b['right']}/{b['n']}" for b in U["calib"]) + ".", "",
              _md_table(POLICY_HEAD, _policy_rows(U["policies"])), "",
              f"Router picks: {U['picks']}.", "", f"**{U['sentence']}**", "",
              f"With {U['n_q']} questions every number here has a wide range (one question = 5 points of accuracy).", ""]
    else:
        L += ["### Unseen questions", "", f"Pending: {R['unseen_pending']}", ""]
    L += ["### Limits", "",
          "- 100 training questions from one hand-written bank and one model; the features are simple text cues.",
          "- Accuracy on this bank is near 100% at L2 and L3, so most of the chance-right signal is the setup "
          "itself; question features add little on top.",
          "- Dollar figures are estimates (tokens x public price), as everywhere on this page.", END]
    return "\n".join(L)


def write_section(md_path: Path, section: str) -> None:
    text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
    if START in text and END in text:
        head, rest = text.split(START, 1)
        tail = rest.split(END, 1)[1]
        text = head + section + tail
    else:
        text = text.rstrip("\n") + "\n\n" + section + "\n"
    md_path.write_text(text, encoding="utf-8")


# ---------------------------------------------------------------- main

def gold_note(report: Path) -> str:
    """One phrase on how the unseen gold answers were checked, read from the check_gold report."""
    if not report.exists():
        return "gold answers checked on DuckDB"
    rep = pd.read_csv(report, dtype=str).fillna("")
    agree = rep[rep["duckdb_bq_agree"] == "yes"]["id"].tolist()
    over = rep[rep["bq_ran"].str.startswith("no (dry run over limit")]["id"].tolist()
    no_sql = rep[(rep["bq_ran"] == "") & (rep["duckdb_bq_agree"] == "")]["id"].tolist()
    parts = [f"gold answers from SQL on DuckDB; {len(agree)} re-run on BigQuery and agreed"]
    if over:
        parts.append(f"{', '.join(over)} DuckDB only (scan over the BigQuery cap)")
    if no_sql:
        parts.append(f"{len(no_sql)} vague with no SQL")
    return ", ".join(parts)


def run(cfg=None, *, bank_path=None, unseen_path=None, db=None, out_md=None, fig=None, model_out=None,
        llm=None, dry_run=None, count=None, n_boot=M.N_BOOT, log=print) -> dict:
    from agent.llm import LLM
    from preflight.draft import make_draft
    from preflight.tokens import PromptTokens, cached_prompt_tokens
    cfg = cfg or load_config()
    name = cfg["models"][cfg["grid"]["model"]]
    lock = resolve("logs/grid.lock")
    bank = read_bank(bank_path) if bank_path else read_bank()
    unseen_p = Path(unseen_path or resolve("questions/unseen.csv"))
    unseen = read_bank(unseen_p) if unseen_p.exists() else []
    qs = {q["id"]: q["question"] for q in bank}
    us = {q["id"]: q["question"] for q in unseen}
    assert not set(qs) & set(us), "unseen ids overlap the bank"
    db = db or resolve("logs/runs.duckdb")
    runs = M.load_runs(db, name)
    llm = llm or LLM(cfg, log=lambda *a: None)
    count = count or llm.count_tokens
    if dry_run is None:
        from agent.run import BigQueryDryRun
        dry_run = BigQueryDryRun(translate=False)  # draft features as the model was trained

    # prompt tokens: exact from the cache for the bank; base + count + offset for unseen questions
    exact = {(qid, lv): cached_prompt_tokens(t, lv, cfg=cfg, cache_dir=llm.cache_dir) for qid, t in qs.items()
             for lv in M.LEVELS}
    pt = PromptTokens(count)
    diffs = {lv: [] for lv in M.LEVELS}
    for qid in [i for i in CHECK_IDS if i in qs]:
        for lv in M.LEVELS:
            if exact[(qid, lv)] is not None:
                diffs[lv].append(exact[(qid, lv)] - pt(qs[qid], lv))
    pt.offset = {lv: float(np.median(d)) if d else 0.0 for lv, d in diffs.items()}
    offset_note = ("(minus a constant " + ", ".join(f"{-v:g}" for v in sorted(set(pt.offset.values())))
                   + " token at the join, learned on 3 bank questions)") if any(pt.offset.values()) else ""

    def bank_tokens(qid, text, lv):
        return exact[(qid, lv)] if exact[(qid, lv)] is not None else pt(text, lv)

    drafts = {qid: make_draft(t, llm, dry_run, cached_only=True) for qid, t in {**qs, **us}.items()}
    rows = M.build_rows(runs[runs["question_id"].isin(qs)], qs, bank_tokens, drafts)

    # cross-validation
    cv = {"Baseline (per-setup averages)": M.cross_validate(rows, M.fit_baseline, name),
          "Model, no draft": M.cross_validate(rows, M.fit_model, name, use_draft=False, n_boot=20),
          "Model + draft SQL": M.cross_validate(rows, M.fit_model, name, use_draft=True, n_boot=20)}
    cvm = {k: M.metrics(v) for k, v in cv.items()}
    use_draft, why = draft_decision(cvm["Model, no draft"], cvm["Model + draft SQL"])
    chosen = cv["Model + draft SQL" if use_draft else "Model, no draft"]
    cv_route = M.route(chosen, THRESHOLD)
    base_route = M.route(cv["Baseline (per-setup averages)"], THRESHOLD)
    cv_pol = policies(chosen, {"Router (model)": cv_route, "Router (baseline averages)": base_route})

    # final model on all bank questions
    final = M.fit_model(rows, use_draft=use_draft, n_boot=n_boot)
    l1_drafts = [d for d in (drafts[q] for q in qs) if d]
    from meter.log import estimate_cost
    draft_cost = float(np.mean([estimate_cost(name, d["input_tokens"], d["output_tokens"], 0) for d in l1_drafts])) \
        if l1_drafts else 0.0
    meta = {"model_name": name, "trained_at": dt.date.today().isoformat(), "trained_on": "questions/bank.csv",
            "n_runs": int(len(rows)), "prompt_version": M.ctx.PROMPT_VERSION, "base_tokens": dict(pt._base),
            "offset": pt.offset, "threshold": THRESHOLD, "draft_cost_usd": draft_cost,
            "cv": {k: {"brier": v["brier"]} for k, v in cvm.items()}}
    M.save(final, Path(model_out or resolve("preflight/model.json")), meta)

    # unseen questions
    U, pending, token_check = None, "", ""
    urun = runs[runs["question_id"].isin(us)]
    if us:
        exp_runs = len(us) * len(M.SETUPS)
        if len(urun) < exp_runs or lock.exists():
            pending = (f"{len(urun)}/{exp_runs} unseen runs logged so far; rerun this script when the unseen grid "
                       f"has finished (`python scripts/run_grid.py --bank questions/unseen.csv`).")
        else:
            utok = {(qid, lv): pt(t, lv) for qid, t in us.items() for lv in M.LEVELS}
            ex = [(utok[k], cached_prompt_tokens(us[k[0]], k[1], cfg=cfg, cache_dir=llm.cache_dir)) for k in utok]
            ex = [(a, b) for a, b in ex if b is not None]
            if ex:
                worst = max(abs(a - b) for a, b in ex)
                token_check = (f"Check on the {len(us)} unseen questions: base + count matched the exact count the "
                               f"real calls reported in {sum(a == b for a, b in ex)}/{len(ex)} prompts (worst "
                               f"difference {worst} token{'s' if worst != 1 else ''}).")
            urows = M.build_rows(urun, us, lambda qid, t, lv: utok[(qid, lv)], drafts)
            upred = M.predict(final, urows, name).join(
                urows[["correct", "out_think", "input_total", "calls", "est_usd"]].add_prefix("actual_"))
            bpred = M.predict(M.fit_baseline(rows), urows, name).join(
                urows[["correct", "out_think", "input_total", "calls", "est_usd"]].add_prefix("actual_"))
            uroute = M.route(upred, THRESHOLD)
            upol = policies(upred, {"Router (model)": uroute, "Router (baseline averages)": M.route(bpred, THRESHOLD)})
            U = {"n_q": len(us), "n_runs": int(len(urows)),
                 "metrics": {"Baseline (per-setup averages)": M.metrics(bpred), "Model (final)": M.metrics(upred)},
                 "policies": [{k: v for k, v in p.items()} for p in upol], "picks": _picks(uroute),
                 "sentence": router_sentence(upol), "pred": upred,
                 "calib": M.calibration(upred), "gold_note": gold_note(unseen_p.with_name(unseen_p.stem + "_gold_check.csv"))}

    y = rows["correct"].to_numpy()
    calib_series = {"bank, held-out folds": chosen}
    if U:
        calib_series["unseen questions"] = U["pred"]
    calib_chart(calib_series, Path(fig or resolve("docs/figures/calibration.png")))
    R = {"use_draft": use_draft, "draft_why": why, "draft_cost": draft_cost, "cv_metrics": cvm,
         "base_rate": float(y.mean()), "brier_base": cvm["Model, no draft"]["brier_base_rate"],
         "calib": M.calibration(chosen), "cv_policies": cv_pol, "cv_picks": _picks(cv_route),
         "cv_sentence": router_sentence(cv_pol),
         "l2_share": _pct(rows[(rows["level"] == "L2") & (~rows["reasoning"])]["correct"].mean()),
         "unseen": U, "unseen_pending": pending, "offset_note": offset_note, "unseen_token_check": token_check}
    write_section(Path(out_md or resolve("docs/results.md")), render(R))
    log(f"draft features {'kept' if use_draft else 'dropped'} ({why}); "
        f"bank router: {R['cv_sentence']} unseen: {U['sentence'] if U else pending}")
    return R


def _picks(route: pd.DataFrame) -> str:
    vc = route["setup"].map(lambda s: M.setup_name(*M.SETUPS[s])).value_counts()
    return ", ".join(f"{k} {v}" for k, v in vc.items())


def main() -> int:
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
