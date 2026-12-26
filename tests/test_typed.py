"""Typed-question quotes: the Python reference, the exported file, and the off-topic check."""
import csv
import json
from pathlib import Path

import pytest

from preflight import features as F
from preflight import model as M
from preflight import typed as T
from questions.check_gold import read_bank
from roi.verdict import GREEN, Setup, verdict
from scripts.analyze import frontier

ROOT = Path(__file__).resolve().parent.parent
EST = json.loads((ROOT / "frontend/public/data/estimator.json").read_text(encoding="utf-8"))
FIX = json.loads((ROOT / "frontend/tests/fixtures/typed_cases.json").read_text(encoding="utf-8"))
SUMMARY = json.loads((ROOT / "frontend/public/data/summary.json").read_text(encoding="utf-8"))


def site_fitted():
    """The exported file back in the shape M.predict reads."""
    zeros = {"coef": [0.0] * len(EST["regs"]["out_think"]["coef"]), "intercept": 0.0}
    full = {str(s): [0.0, 0.0] for s in range(8)}
    return {"kind": "model", "design": {"use_draft": False, **EST["design"]}, "clf": zeros, "boot": [],
            "regs": {**EST["regs"], "calls": zeros}, "quantiles": {**EST["quantiles"], "calls": full},
            "base_tokens": EST["base_tokens"], "offset": EST["offset"], "range": EST["range"]}


def test_approx_tokens_and_clean():
    assert T.clean("  how many\n\n claims ? ") == "how many claims ?"
    assert T.approx_tokens("How many claims in 2025?") == 9  # 4 words, 4 digits, 1 mark
    assert T.approx_tokens("") == 0


def test_exported_estimator_gives_the_fixture_numbers():
    """estimator.json alone reproduces typed_cases.json, so the site file and the fixture are in sync."""
    prices = {"gemini": {EST["model"]: {"input_per_1m": EST["price_per_1m"][0], "output_per_1m": EST["price_per_1m"][1]}}}
    f = site_fitted()
    for c in FIX["cases"]:
        q = T.clean(c["q"])
        assert T.off_topic(q) == c["off_topic"] and T.approx_tokens(q) == c["approx_tokens"]
        p = T.predict(q, f, EST["model"], prices)
        assert list(round(a + b) for a, b in zip(p["input_total"], p["out_think"])) == [t[0] for t in c["tokens"]]
        assert p["est_usd"].tolist() == pytest.approx([u[0] for u in c["est_usd"]], rel=1e-9)
        for t, u in zip(c["tokens"], c["est_usd"]):
            assert 0 < t[1] <= t[0] <= t[2] and 0 < u[1] <= u[0] <= u[2]


def test_odd_input_cannot_blow_up_a_price():
    f = site_fitted()
    longest = max(M.predict(f, T.typed_rows("claims " * n, f), EST["model"])["est_usd"].max() for n in (1, 40, 5000))
    assert longest < 5 * max(s["avg_est_usd"] for s in SUMMARY["by_config"])


def test_measured_accuracy_matches_the_dashboard():
    assert [(s["level"], s["reasoning"], s["n"], s["right"]) for s in EST["setups"]] == \
        [(c["level"], c["reasoning"], c["n"], c["right"]) for c in SUMMARY["by_config"]]
    assert [[s["lo"], s["hi"]] for s in EST["setups"]] == [[b["lo"], b["hi"]] for b in SUMMARY["budget"]["setups"]]


def test_best_pick_follows_the_best_value_rule():
    for c in FIX["cases"][::7]:
        rows = [{"name": s["name"], "i": i, "acc": s["right"] / s["n"], "tokens": t[0], "usd": u[0]}
                for i, (s, t, u) in enumerate(zip(EST["setups"], c["tokens"], c["est_usd"]))]
        front, _ = frontier(rows)
        for value, want in zip(FIX["values"], c["picks"]):
            pick = front[0]
            for nxt in front[1:]:
                v = verdict(Setup(pick["name"], pick["acc"], pick["tokens"], pick["usd"]),
                            Setup(nxt["name"], nxt["acc"], nxt["tokens"], nxt["usd"]), value)
                if v.color == GREEN and EST["real"][pick["i"]][nxt["i"]]:
                    pick = nxt
            assert pick["name"] == want


def test_word_lists_come_from_features():
    assert EST["features"] == list(F.QUESTION_FEATURES) and EST["keywords"] == F.KEYWORDS
    assert set(EST["vocab"]) == set(F.schema_vocab()) and set(EST["stop"]) == F.STOP


def test_off_topic_check_results_are_the_documented_ones():
    """A record, not a target: the check was not tuned to questions/guard_check.csv."""
    logged = [q for p in ("questions/bank.csv", "questions/unseen.csv") for q in read_bank(ROOT / p)]
    assert [q["id"] for q in logged if T.off_topic(q["question"])] == ["Q096"]
    with open(ROOT / "questions/guard_check.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    stopped = {k: [sum(T.off_topic(r["question"]) for r in rows if r["kind"] == k), sum(r["kind"] == k for r in rows)]
               for k in ("offtopic", "reuses_words", "answerable")}
    assert stopped == {"offtopic": [14, 14], "reuses_words": [0, 16], "answerable": [4, 12]}
