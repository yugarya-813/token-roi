"""Worth-it verdict: is a richer setup B worth its extra cost over a cheaper setup A?

Rule (CLAUDE.md):
- acc_B <= acc_A                         -> RED    "Not worth it: more tokens didn't help."
- cost per extra right < 0.8 x value     -> GREEN  "Worth it"
- within +/-20% of value                 -> YELLOW "Close call"
- otherwise                              -> RED    "Not worth it"
Dollar figures are ESTIMATES (tokens x public paid price).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

GREEN, YELLOW, RED = "green", "yellow", "red"


@dataclass(frozen=True)
class Setup:
    name: str
    accuracy: float          # 0..1
    tokens: float            # per question
    cost: float              # est. USD per question
    predicted: bool = False  # accuracy is a prediction -> say "about" and show the range
    acc_low: float | None = None
    acc_high: float | None = None


@dataclass(frozen=True)
class Verdict:
    color: str
    label: str
    sentence: str
    extra_tokens: float
    extra_cost: float
    extra_right_per_100: float
    cost_per_extra_right: float | None
    tokens_per_extra_right: float | None

    def as_dict(self) -> dict:
        return asdict(self)


def fmt_usd(x: float) -> str:
    """$1.20, $0.03, $0.0012, $0.00093: two significant digits below a cent."""
    if x == 0:
        return "$0"
    sign = "-" if x < 0 else ""
    a = abs(x)
    if a >= 0.01:
        return f"{sign}${a:,.2f}"
    s = f"{a:.2g}"
    if "e" in s:
        mant, exp = s.split("e")
        s = f"{a:.{-int(exp) + len(mant.replace('.', '')) - 1}f}"
    return f"{sign}${s}"


def _right(s: Setup) -> str:
    n = round(s.accuracy * 100)
    if not s.predicted:
        return f"{n}"
    if s.acc_low is not None and s.acc_high is not None:
        return f"about {n} (range {round(s.acc_low * 100)}-{round(s.acc_high * 100)})"
    return f"about {n}"


def verdict(a: Setup, b: Setup, value: float = 1.00) -> Verdict:
    """Compare cheaper setup a with richer setup b. value = what one right answer is worth (USD)."""
    extra_tokens = b.tokens - a.tokens
    extra_cost = b.cost - a.cost
    delta = b.accuracy - a.accuracy
    head = (f"Out of 100 questions like this, {a.name} gets {_right(a)} right for {fmt_usd(a.cost * 100)} "
            f"and {b.name} gets {_right(b)} right for {fmt_usd(b.cost * 100)}.")
    if delta <= 0:
        return Verdict(RED, "Not worth it", f"{head} More tokens didn't help. Not worth it.",
                       extra_tokens, extra_cost, delta * 100, None, None)
    per = extra_cost / delta
    tok_per = extra_tokens / delta
    n_more = round(delta * 100)
    small = delta * 100 < 1  # a gain under one right answer per 100 must not read as "0 more"
    if extra_cost <= 0:
        gets = "less than 1 more right answer per 100" if small else f"{n_more} more right"
        buys = f"It costs no more and gets {gets}."
    else:
        more = "less than 1 more right answer per 100" if small else f"{n_more} more right answer{'s' if n_more != 1 else ''}"
        buys = f"The extra {fmt_usd(extra_cost * 100)} buys {more} ({fmt_usd(per)} each)."
    r = round(per, 9)  # exact boundaries must not flip on float noise
    if r < round(0.8 * value, 9):
        color, label = GREEN, "Worth it"
    elif r <= round(1.2 * value, 9):
        color, label = YELLOW, "Close call"
    else:
        color, label = RED, "Not worth it"
    return Verdict(color, label, f"{head} {buys} {label}.", extra_tokens, extra_cost, delta * 100, per, tok_per)
