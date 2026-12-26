"""Price quote for a question typed on the static site: no LLM call, no countTokens request, no draft SQL.

This is the Python reference for frontend/src/data/estimator.ts, which must give the same numbers
(frontend/tests/fixtures/typed_cases.json, written by scripts/export_estimator.py).

It differs from preflight/estimate.py in four ways:
- No draft SQL, so it uses the smaller "no draft" model. preflight/model.json is not used or changed.
- Question tokens are approximated from the text (words, digits and marks), not counted by the API.
- Chance right is not predicted: without the draft it barely beats the averages. Each setup's measured
  accuracy on the question bank is used instead, for the verdict and for the best pick.
- Feature values outside the range seen in training are held at its edge, so odd input can't blow up a price.
Dollar figures are ESTIMATES (tokens x public paid price).
"""
from __future__ import annotations

import re

import pandas as pd

from preflight import model as M
from preflight.features import QUESTION_FEATURES, question_features

MAX_CHARS = 300  # about twice the longest logged question (140); longer text gets no price
TOKEN = re.compile(r"[A-Za-z]+|[0-9]|[^A-Za-z0-9\s]")


def clean(text: str) -> str:
    """One line, single spaces."""
    return " ".join(text.split())


def approx_tokens(text: str) -> int:
    """Rough question tokens: one per word, digit or mark."""
    return len(TOKEN.findall(text))


def off_topic(text: str) -> bool:
    """True when no word in the question points to one of the five tables. A plain word check: it stops some
    answerable questions and passes off-topic ones that reuse our words (results: docs/typed-quote.md)."""
    return question_features(text)["n_tables"] == 0


def typed_rows(text: str, fitted: dict) -> pd.DataFrame:
    """One row per setup, as M.feature_rows, with features held inside the training range."""
    toks = {lv: fitted["base_tokens"][lv] + fitted["offset"][lv] + approx_tokens(text) for lv in M.LEVELS}
    rows = M.feature_rows(text, toks)
    for c, (lo, hi) in fitted["range"].items():
        rows[c] = rows[c].clip(lo, hi)
    return rows


def predict(text: str, fitted: dict, model_name: str, prices: dict | None = None, on=None) -> pd.DataFrame:
    """Tokens and est. $ per setup, with the 80% range (columns as in M.predict; p is not used)."""
    return M.predict(fitted, typed_rows(text, fitted), model_name, on, prices)


def slim(fitted: dict, train: pd.DataFrame, base_tokens: dict, offset: dict, digits: int = 7) -> dict:
    """The parts of a fitted no-draft model a price needs, rounded, plus the training range per feature.
    The chance-right part is replaced by zeros: the site does not show it."""
    def r(x):
        if isinstance(x, dict):
            return {k: r(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [r(v) for v in x]
        return float(f"{x:.{digits}g}") if isinstance(x, float) else x
    regs = {t: r(fitted["regs"][t]) for t in M.REG_TARGETS}
    n = len(regs["out_think"]["coef"])
    return {"kind": "model", "design": r(fitted["design"]), "regs": regs, "quantiles": r(fitted["quantiles"]),
            "clf": {"coef": [0.0] * n, "intercept": 0.0}, "boot": [],
            "base_tokens": dict(base_tokens), "offset": dict(offset),
            "range": {c: [float(train[c].min()), float(train[c].max())] for c in QUESTION_FEATURES}}
