"""Grading rule: compare an answer to the stored gold answer. No AI judge.

- count:         exact integer match
- sum, average:  within rel_tol (default 0.1%) of gold
- list:          same items in the same order (case and whitespace ignored)
- cannot_answer: the answer must be CANNOT_ANSWER (the agent declined)
"""
from __future__ import annotations

import json
import math
from typing import Any

ANSWER_TYPES = ("count", "sum", "average", "list", "cannot_answer")
CANNOT_ANSWER = "cannot_answer"
DEFAULT_REL_TOL = 0.001


def parse_gold(text: str, answer_type: str) -> Any:
    if answer_type == "cannot_answer":
        return CANNOT_ANSWER
    if text is None or str(text).strip() == "":
        raise ValueError("gold answer is empty")
    if answer_type == "count":
        return int(float(text))
    if answer_type in ("sum", "average"):
        return float(text)
    if answer_type == "list":
        return json.loads(text)
    raise ValueError(f"unknown answer_type {answer_type!r}")


def format_gold(value: Any, answer_type: str) -> str:
    if answer_type == "cannot_answer":
        return ""
    if answer_type == "count":
        return str(int(value))
    if answer_type in ("sum", "average"):
        return repr(float(value))
    if answer_type == "list":
        return json.dumps([_norm_item(v) for v in value])
    raise ValueError(f"unknown answer_type {answer_type!r}")


def _norm_item(v: Any) -> str:
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str(v).split()).casefold()


def _num(x: Any) -> float | None:
    if x is None or isinstance(x, bool):
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def grade(answer: Any, gold: Any, answer_type: str, rel_tol: float = DEFAULT_REL_TOL) -> bool:
    if answer_type not in ANSWER_TYPES:
        raise ValueError(f"unknown answer_type {answer_type!r}")
    if answer_type == "cannot_answer":
        return isinstance(answer, str) and answer.strip().casefold() == CANNOT_ANSWER
    if isinstance(answer, str) and answer.strip().casefold() == CANNOT_ANSWER:
        return False  # declined a question that has an answer
    if answer_type == "list":
        if not isinstance(answer, (list, tuple)):
            return False
        return [_norm_item(a) for a in answer] == [_norm_item(g) for g in gold]
    a, g = _num(answer), _num(gold)
    if a is None or g is None:
        return False
    if answer_type == "count":
        return a.is_integer() and int(a) == int(g)
    if g == 0:
        return a == 0
    return abs(a - g) <= rel_tol * abs(g)
