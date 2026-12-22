"""Router: pick the setup the worth-it verdict favors, and block huge scans.

Rules (config.yaml `router`):
- value (default): the setup with the highest expected value per question,
  chance_right x value_of_right_answer - est. $. Ties go to the cheaper setup.
- threshold: the cheapest setup with predicted chance right >= threshold, else the highest chance
  (the Phase 7 rule, same as preflight.model.route).
Scan limit: a query whose BigQuery dry run says it would scan more than max_scan_bytes is not run.
Before running, the only scan estimate is the draft SQL's dry run (one per question); at run time the
real SQL's dry run decides (agent.run.run_question(max_scan_bytes=...)).
Dollar figures are ESTIMATES (tokens x public paid price).
"""
from __future__ import annotations

from roi.verdict import Setup, fmt_usd, verdict

RULES = ("value", "threshold")


def fmt_bytes(n: float) -> str:
    if n >= 1e9:
        return f"{n / 1e9:.1f} GB"
    if n >= 1e6:
        return f"{n / 1e6:.0f} MB"
    return f"{n / 1e3:.0f} KB"


def scan_check(n_bytes: int | None, limit: int | None, *, source: str = "this query") -> dict:
    """{"blocked", "reason"}. A missing estimate or no limit never blocks."""
    if limit is None:
        return {"blocked": False, "reason": "No scan limit set."}
    if n_bytes is None:
        return {"blocked": False, "reason": f"No scan estimate for {source}; the {fmt_bytes(limit)} limit "
                                            f"is checked on the real SQL before it runs, and a query whose "
                                            f"scan cannot be checked is not run."}
    if n_bytes > limit:
        return {"blocked": True, "reason": f"Blocked: {source} would scan about {fmt_bytes(n_bytes)}, over your "
                                           f"{fmt_bytes(limit)} limit."}
    return {"blocked": False, "reason": f"Scan OK: {source} would scan about {fmt_bytes(n_bytes)}, under your "
                                        f"{fmt_bytes(limit)} limit."}


def expected_value(p: float, est_usd: float, value: float) -> float:
    return p * value - est_usd


def _mid(x):
    return x[0] if isinstance(x, (list, tuple)) else x


def _as_setup(s: dict) -> Setup:
    p = s["chance_right"]
    lo, hi = (p[1], p[2]) if isinstance(p, (list, tuple)) else (None, None)
    return Setup(s["name"], _mid(p), s.get("total_tokens", 0), _mid(s["est_usd"]), True, lo, hi)


def pick_index(ps, usds, *, value: float, rule: str = "value", threshold: float = 0.9) -> int:
    """Index of the chosen setup, from predicted chance right and est. $ per question."""
    if rule not in RULES:
        raise ValueError(f"unknown router rule {rule!r}; use one of {RULES}")
    idx = range(len(ps))
    if rule == "threshold":
        ok = [i for i in idx if ps[i] >= threshold]
        return min(ok, key=lambda i: usds[i]) if ok else max(idx, key=lambda i: ps[i])
    # highest expected value; ties (to 1e-12) go to the cheaper setup
    return max(idx, key=lambda i: (round(expected_value(ps[i], usds[i], value), 12), -usds[i]))


def choose(setups: list[dict], *, value: float = 1.0, max_scan_bytes: int | None = None,
           scan_bytes: int | None = None, rule: str = "value", threshold: float = 0.9) -> dict:
    """setups: preflight.estimate.quote()["setups"]. scan_bytes: the draft SQL's dry-run bytes (or None).
    -> {"blocked", "pick", "reason", "scan", "ranking"}."""
    scan = scan_check(scan_bytes, max_scan_bytes, source="the draft SQL for this question")
    if scan["blocked"]:
        return {"blocked": True, "pick": None, "scan": scan, "ranking": [],
                "reason": scan["reason"] + " No setup is run; ask a narrower question or raise the limit."}
    ps = [_mid(s["chance_right"]) for s in setups]
    usds = [_mid(s["est_usd"]) for s in setups]
    i = pick_index(ps, usds, value=value, rule=rule, threshold=threshold)
    order = sorted(range(len(setups)), key=lambda j: -expected_value(ps[j], usds[j], value))
    ranking = [{"name": setups[j]["name"], "chance_right": ps[j], "est_usd": usds[j],
                "expected_value": expected_value(ps[j], usds[j], value)} for j in order]
    pick = setups[i]
    reason = _reason(setups, i, ps, usds, value, rule, threshold)
    return {"blocked": False, "pick": pick, "scan": scan, "ranking": ranking, "reason": reason}


def _reason(setups, i, ps, usds, value, rule, threshold) -> str:
    pick = setups[i]
    head = (f"Picked {pick['name']}: about {round(ps[i] * 100)}% likely right for est. "
            f"{fmt_usd(usds[i] * 100)} per 100 questions.")
    if rule == "threshold":
        why = (f" It is the cheapest setup predicted at least {threshold:.0%} right." if ps[i] >= threshold else
               f" No setup is predicted {threshold:.0%} right, so this is the most likely one.")
        return head + why
    # the strongest alternative: the most accurate setup that is not the pick (else the cheapest one)
    others = [j for j in range(len(setups)) if j != i]
    if not others:
        return head
    richer = [j for j in others if ps[j] > ps[i]]
    if richer:
        j = max(richer, key=lambda k: (ps[k], -usds[k]))
        v = verdict(_as_setup(pick), _as_setup(setups[j]), value)
        return f"{head} Versus {setups[j]['name']}: {v.sentence}"
    cheaper = [k for k in others if usds[k] < usds[i]]
    if cheaper:  # why paying more beats the best cheaper alternative
        j = max(cheaper, key=lambda k: expected_value(ps[k], usds[k], value))
        v = verdict(_as_setup(setups[j]), _as_setup(pick), value)
        return f"{head} Versus {setups[j]['name']}: {v.sentence}"
    return head + " No other setup is predicted to be more accurate."
