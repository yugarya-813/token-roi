"""Train and evaluate the pre-flight estimator on logged runs.

Rows: one per question x setup (level x reasoning). Features come from preflight/features.py only.
Targets per setup: right or not, output + thinking tokens, total input tokens, LLM calls, est. $.

- Baseline: per-setup averages from the training questions.
- Model: one pooled logistic regression for chance right; Ridge regressions on log tokens and on calls.
  Features: setup one-hot + standardized question features + (question features x level index) +
  (question features x reasoning) + log prompt tokens [+ draft-SQL features].
  C / alpha picked by inner cross-validation grouped by question.
- Ranges: chance right = 10th-90th percentile over question-bootstrap refits; tokens = 10th-90th
  percentile of out-of-fold log residuals per setup (an 80% range).
- Cross-validation is always grouped by question, so the 8 setups of a question stay in one fold.
Dollar figures are ESTIMATES (tokens x public price in meter/prices.yaml).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from agent import context as ctx
from meter.log import model_price
from preflight.linear import group_kfold, logistic_fit, ridge_fit
from preflight.features import DRAFT_FEATURES, QUESTION_FEATURES, draft_features, question_features

LEVELS = list(ctx.LEVELS)
SETUPS = [(lv, r) for lv in LEVELS for r in (False, True)]
C_GRID = (0.03, 0.1, 0.3, 1.0, 3.0)
ALPHA_GRID = (0.3, 1.0, 3.0, 10.0, 30.0)
Q_LO, Q_HI = 0.10, 0.90
N_BOOT = 100
SEED = 7


def setup_name(level: str, reasoning: bool) -> str:
    return f"{level} reasoning {'on' if reasoning else 'off'}"


# ---------------------------------------------------------------- data

def load_runs(db: Path, model: str, ids: set[str] | None = None, tries: int = 20):
    """Latest logged row per question x setup (read-only). Retries while a grid writer holds the file."""
    import duckdb
    from scripts.analyze import load_runs as _load
    for i in range(tries):
        try:
            with duckdb.connect(str(db), read_only=True) as con:
                df = _load(con, model, ctx.PROMPT_VERSION)
            break
        except duckdb.IOException:
            if i == tries - 1:
                raise
            time.sleep(0.5)
    if ids is not None:
        df = df[df["question_id"].isin(ids)]
    return df.reset_index(drop=True)


def build_rows(runs: pd.DataFrame, questions: dict[str, str], prompt_tokens, drafts: dict | None = None):
    """runs: load_runs() frame. questions: id -> text. prompt_tokens(qid, text, level) -> int.
    drafts: id -> draft dict (or None). Returns one row per run with features and targets."""
    qf = {qid: question_features(t) for qid, t in questions.items()}
    df_ = {qid: draft_features((drafts or {}).get(qid)) for qid in questions}
    rows = []
    for _, r in runs.iterrows():
        qid = r["question_id"]
        if qid not in questions:
            continue
        lv, rs = r["level"], bool(r["reasoning"])
        rows.append({
            "question_id": qid, "level": lv, "reasoning": rs, "setup": SETUPS.index((lv, rs)),
            "prompt_tokens": float(prompt_tokens(qid, questions[qid], lv)),
            **qf[qid], **df_[qid],
            "correct": int(bool(r["correct"])),
            "out_think": float(r["output_tokens"] + r["thinking_tokens"]),
            "input_total": float(r["input_tokens"]),
            "calls": float(r["llm_calls"]),
            "est_usd": float(r["est_usd"]),
        })
    return pd.DataFrame(rows)


def feature_rows(question: str, prompt_tokens_by_level: dict[str, int], draft: dict | None = None):
    """Rows for a new question (no targets), one per setup."""
    f, d = question_features(question), draft_features(draft)
    return pd.DataFrame([{"question_id": "new", "level": lv, "reasoning": rs, "setup": SETUPS.index((lv, rs)),
                          "prompt_tokens": float(prompt_tokens_by_level[lv]), **f, **d} for lv, rs in SETUPS])


# ---------------------------------------------------------------- design matrix

@dataclass
class Design:
    use_draft: bool = False
    mean: dict = field(default_factory=dict)
    std: dict = field(default_factory=dict)

    @property
    def base_cols(self) -> list[str]:
        return list(QUESTION_FEATURES) + (list(DRAFT_FEATURES) if self.use_draft else [])

    def fit(self, rows: pd.DataFrame) -> "Design":
        for c in self.base_cols + ["log_prompt"]:
            v = self._raw(rows, c)
            self.mean[c], self.std[c] = float(v.mean()), float(v.std()) or 1.0
        return self

    @staticmethod
    def _raw(rows, c):
        return np.log(rows["prompt_tokens"].to_numpy(float)) if c == "log_prompt" else rows[c].to_numpy(float)

    def transform(self, rows: pd.DataFrame) -> np.ndarray:
        n = len(rows)
        onehot = np.zeros((n, len(SETUPS)))
        onehot[np.arange(n), rows["setup"].to_numpy(int)] = 1
        z = np.column_stack([(self._raw(rows, c) - self.mean[c]) / self.std[c] for c in self.base_cols])
        lvl = (rows["level"].map(LEVELS.index).to_numpy(float) / (len(LEVELS) - 1))[:, None]
        rs = rows["reasoning"].astype(float).to_numpy()[:, None]
        lp = ((self._raw(rows, "log_prompt") - self.mean["log_prompt"]) / self.std["log_prompt"])[:, None]
        return np.hstack([onehot, z, z * lvl, z * rs, lp])

    def to_dict(self):
        return {"use_draft": self.use_draft, "mean": self.mean, "std": self.std}

    @classmethod
    def from_dict(cls, d):
        return cls(d["use_draft"], d["mean"], d["std"])


# ---------------------------------------------------------------- fitting

def _brier(p, y) -> float:
    return float(np.mean((np.asarray(p) - np.asarray(y)) ** 2))


def _inner_pick(rows, grid, fit_score, k=4):
    """Pick the hyper-parameter with the best mean score (lower = better) on inner grouped folds."""
    groups = rows["question_id"].to_numpy()
    folds = list(group_kfold(groups, k))
    best, best_s = grid[0], math.inf
    for g in grid:
        s = np.mean([fit_score(rows.iloc[tr], rows.iloc[te], g) for tr, te in folds])
        if s < best_s:
            best, best_s = g, s
    return best


def _fit_clf(rows, design, C):
    y = rows["correct"].to_numpy(int)
    if len(set(y)) < 2:  # all right or all wrong: constant model
        return {"coef": [0.0] * design.transform(rows.iloc[:1]).shape[1],
                "intercept": float(np.log((y.mean() + 1e-3) / (1 - y.mean() + 1e-3)))}
    coef, b = logistic_fit(design.transform(rows), y, C)
    return {"coef": coef.tolist(), "intercept": b}


def _p(clf, X):
    return 1 / (1 + np.exp(-(X @ np.asarray(clf["coef"]) + clf["intercept"])))


def _fit_ridge(X, y, alpha):
    coef, b = ridge_fit(X, y, alpha)
    return {"coef": coef.tolist(), "intercept": b}


def _lin(m, X):
    return X @ np.asarray(m["coef"]) + m["intercept"]


REG_TARGETS = {"out_think": True, "input_total": True, "calls": False}  # name -> fit on log1p?


def _ty(rows, t):
    v = rows[t].to_numpy(float)
    return np.log1p(v) if REG_TARGETS[t] else v


def fit_model(rows: pd.DataFrame, use_draft: bool = False, n_boot: int = N_BOOT, seed: int = SEED,
              residual_rows: pd.DataFrame | None = None) -> dict:
    """Fit on rows; hyper-parameters by inner grouped CV; residual quantiles from inner out-of-fold."""
    design = Design(use_draft).fit(rows)

    def clf_score(tr, te, C):
        d = Design(use_draft).fit(tr)
        return _brier(_p(_fit_clf(tr, d, C), d.transform(te)), te["correct"])

    C = _inner_pick(rows, C_GRID, clf_score)
    X = design.transform(rows)
    clf = _fit_clf(rows, design, C)
    regs, alphas = {}, {}
    for t in REG_TARGETS:
        def reg_score(tr, te, a, t=t):
            d = Design(use_draft).fit(tr)
            return float(np.mean(np.abs(_lin(_fit_ridge(d.transform(tr), _ty(tr, t), a), d.transform(te)) - _ty(te, t))))
        alphas[t] = _inner_pick(rows, ALPHA_GRID, reg_score)
        regs[t] = _fit_ridge(X, _ty(rows, t), alphas[t])

    # residual quantiles per setup, from inner out-of-fold predictions on the training rows only
    groups = rows["question_id"].to_numpy()
    resid = {t: np.zeros(len(rows)) for t in REG_TARGETS}
    for tr, te in group_kfold(groups, 5):
        d = Design(use_draft).fit(rows.iloc[tr])
        Xtr, Xte = d.transform(rows.iloc[tr]), d.transform(rows.iloc[te])
        for t in REG_TARGETS:
            resid[t][te] = _ty(rows.iloc[te], t) - _lin(_fit_ridge(Xtr, _ty(rows.iloc[tr], t), alphas[t]), Xte)
    quant = {t: {str(s): [float(np.quantile(resid[t][rows["setup"] == s], Q_LO)),
                          float(np.quantile(resid[t][rows["setup"] == s], Q_HI))]
                 for s in range(len(SETUPS)) if (rows["setup"] == s).any()} for t in REG_TARGETS}

    # bootstrap refits by question for the chance-right range
    rng = np.random.default_rng(seed)
    qids = np.array(sorted(rows["question_id"].unique()))
    by_q = {q: idx for q, idx in rows.groupby("question_id").indices.items()}
    boots = []
    for _ in range(n_boot):
        pick = rng.choice(qids, size=len(qids), replace=True)
        idx = np.concatenate([by_q[q] for q in pick])
        b = _fit_clf(rows.iloc[idx], design, C)
        boots.append([round(c, 5) for c in b["coef"]] + [round(b["intercept"], 5)])
    return {"kind": "model", "design": design.to_dict(), "C": C, "alphas": alphas, "clf": clf, "regs": regs,
            "quantiles": quant, "boot": boots, "n_questions": int(len(qids))}


def fit_baseline(rows: pd.DataFrame) -> dict:
    out = {"kind": "baseline", "setups": {}, "n_questions": int(rows["question_id"].nunique())}
    for s, g in rows.groupby("setup"):
        k, n = int(g["correct"].sum()), len(g)
        out["setups"][str(s)] = {
            "p": k / n, "p_lo": _beta_q(k, n, Q_LO), "p_hi": _beta_q(k, n, Q_HI),
            **{t: [float(g[t].mean()), float(g[t].quantile(Q_LO)), float(g[t].quantile(Q_HI))]
               for t in REG_TARGETS}}
    return out


def _beta_q(k, n, q):
    from scipy.stats import beta
    return float(beta.ppf(q, k + 0.5, n - k + 0.5))


# ---------------------------------------------------------------- prediction

def predict(fitted: dict, rows: pd.DataFrame, model_name: str, on: dt.date | None = None,
            prices: dict | None = None) -> pd.DataFrame:
    """Per-row predictions: p (+ range), tokens (+ 80% range), calls, est. $ (+ range)."""
    pin, pout = model_price(model_name, on or dt.date.today(), prices)
    out = rows[["question_id", "level", "reasoning", "setup"]].copy()
    if fitted["kind"] == "baseline":
        S = fitted["setups"]
        for t in REG_TARGETS:
            out[t] = [S[str(s)][t][0] for s in rows["setup"]]
            out[t + "_lo"] = [S[str(s)][t][1] for s in rows["setup"]]
            out[t + "_hi"] = [S[str(s)][t][2] for s in rows["setup"]]
        out["p"] = [S[str(s)]["p"] for s in rows["setup"]]
        out["p_lo"] = [S[str(s)]["p_lo"] for s in rows["setup"]]
        out["p_hi"] = [S[str(s)]["p_hi"] for s in rows["setup"]]
    else:
        d = Design.from_dict(fitted["design"])
        X = d.transform(rows)
        out["p"] = _p(fitted["clf"], X)
        if fitted["boot"]:
            B = np.asarray(fitted["boot"])
            P = 1 / (1 + np.exp(-(X @ B[:, :-1].T + B[:, -1])))
            out["p_lo"], out["p_hi"] = np.quantile(P, Q_LO, axis=1), np.quantile(P, Q_HI, axis=1)
        else:
            out["p_lo"] = out["p_hi"] = out["p"]
        for t, logged in REG_TARGETS.items():
            mu = _lin(fitted["regs"][t], X)
            q = np.array([fitted["quantiles"][t].get(str(s), [0.0, 0.0]) for s in rows["setup"]])
            lo, hi = mu + q[:, 0], mu + q[:, 1]
            if logged:
                mu, lo, hi = np.expm1(mu), np.expm1(lo), np.expm1(hi)
            # the range always contains the point prediction (residual quantiles can sit on one side of it)
            lo, hi = np.minimum(lo, mu), np.maximum(hi, mu)
            out[t], out[t + "_lo"], out[t + "_hi"] = np.maximum(mu, 0), np.maximum(lo, 0), np.maximum(hi, 0)
        out["calls"] = out["calls"].clip(lower=1)
    out["p_lo"] = np.minimum(out["p_lo"], out["p"])
    out["p_hi"] = np.maximum(out["p_hi"], out["p"])
    for sfx in ("", "_lo", "_hi"):
        out["est_usd" + sfx] = (out["input_total" + sfx] * pin + out["out_think" + sfx] * pout) / 1e6
    return out


# ---------------------------------------------------------------- evaluation

def cross_validate(rows: pd.DataFrame, fitter, model_name: str, k: int = 5, **kw) -> pd.DataFrame:
    """Out-of-fold predictions for every row; folds grouped by question."""
    groups = rows["question_id"].to_numpy()
    parts = []
    for tr, te in group_kfold(groups, k):
        f = fitter(rows.iloc[tr], **kw)
        parts.append(predict(f, rows.iloc[te], model_name).set_index(rows.index[te]))
    pred = pd.concat(parts).sort_index()
    return pred.join(rows[["correct", "out_think", "input_total", "calls", "est_usd"]].add_prefix("actual_"))


def metrics(pred: pd.DataFrame) -> dict:
    y, p = pred["actual_correct"].to_numpy(), pred["p"].to_numpy()
    m = {"n": int(len(pred)), "brier": _brier(p, y), "brier_base_rate": _brier(np.full_like(p, y.mean()), y)}
    for t in ("out_think", "input_total", "calls", "est_usd"):
        a, e = pred["actual_" + t].to_numpy(float), pred[t].to_numpy(float)
        err = np.abs(e - a)
        m[t] = {"mdae": float(np.median(err)),
                "mdape": float(np.median(err[a > 0] / a[a > 0])) if (a > 0).any() else None}
        if t + "_lo" in pred:
            m[t]["coverage"] = float(np.mean((a >= pred[t + "_lo"]) & (a <= pred[t + "_hi"])))
    return m


def calibration(pred: pd.DataFrame, bins: int = 10) -> list[dict]:
    edges = np.linspace(0, 1, bins + 1)
    out = []
    for i in range(bins):
        lo, hi = edges[i], edges[i + 1]
        sel = (pred["p"] >= lo) & ((pred["p"] < hi) if i < bins - 1 else (pred["p"] <= hi))
        g = pred[sel]
        if len(g):
            out.append({"lo": float(lo), "hi": float(hi), "n": int(len(g)), "mean_p": float(g["p"].mean()),
                        "right": int(g["actual_correct"].sum())})
    return out


def route(pred: pd.DataFrame, threshold: float = 0.9) -> pd.DataFrame:
    """Per question: the cheapest predicted setup with chance right >= threshold, else the highest chance."""
    picks = []
    for _, g in pred.groupby("question_id"):
        ok = g[g["p"] >= threshold]
        picks.append(ok.loc[ok["est_usd"].idxmin()] if len(ok) else g.loc[g["p"].idxmax()])
    return pd.DataFrame(picks)


# ---------------------------------------------------------------- persistence

def save(fitted: dict, path: Path, meta: dict) -> None:
    path.write_text(json.dumps({**meta, **fitted}, separators=(",", ":")), encoding="utf-8")


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
