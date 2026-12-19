"""Retry with exponential backoff for transient API errors (429 rate limit, 503 overloaded).

Every LLM call goes through call_with_retry. Errors are matched by their HTTP status code
(google-genai errors carry it as `.code`). Other errors are raised at once.
"""
from __future__ import annotations

import random
import re
import time
from typing import Any, Callable, Iterable, TypeVar

T = TypeVar("T")

DEFAULTS = {"max_attempts": 6, "base_delay_s": 2.0, "max_delay_s": 60.0, "retry_on": (429, 503)}


class RetryGaveUp(RuntimeError):
    """Raised instead of waiting when the server asks for a longer wait than max_delay_s."""


def status_code(err: BaseException) -> int | None:
    for attr in ("code", "status_code"):
        v = getattr(err, attr, None)
        if isinstance(v, int):
            return v
    resp = getattr(err, "response", None)
    v = getattr(resp, "status_code", None)
    return v if isinstance(v, int) else None


def server_delay_s(err: BaseException) -> float | None:
    """Wait the server asked for: RetryInfo.retryDelay ("37s") in error details, or Retry-After."""
    details = getattr(err, "details", None)
    m = re.search(r"retryDelay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", str(details or ""))
    if m:
        return float(m.group(1))
    resp = getattr(err, "response", None)
    headers = getattr(resp, "headers", None) or {}
    try:
        ra = headers.get("retry-after") or headers.get("Retry-After")
        return float(ra) if ra is not None else None
    except (TypeError, ValueError, AttributeError):
        return None


def call_with_retry(fn: Callable[[], T], *, max_attempts: int = DEFAULTS["max_attempts"],
                    base_delay_s: float = DEFAULTS["base_delay_s"],
                    max_delay_s: float = DEFAULTS["max_delay_s"],
                    retry_on: Iterable[int] = DEFAULTS["retry_on"],
                    sleep: Callable[[float], Any] = time.sleep,
                    log: Callable[[str], Any] = print,
                    label: str = "call") -> T:
    retry_on = set(retry_on)
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            code = status_code(e)
            if code not in retry_on or attempt == max_attempts:
                raise
            asked = server_delay_s(e)
            if asked is not None and asked > max_delay_s:
                raise RetryGaveUp(f"{label}: HTTP {code}, server asks to wait {asked:.0f}s "
                                  f"(> max {max_delay_s:.0f}s); quota likely used up") from e
            backoff = random.uniform(0, min(max_delay_s, base_delay_s * 2 ** (attempt - 1)))
            wait = max(asked or 0.0, backoff)
            log(f"  retry {label}: HTTP {code}, attempt {attempt}/{max_attempts}, waiting {wait:.1f}s")
            sleep(wait)
    raise AssertionError("unreachable")


def retry_settings(cfg: dict) -> dict:
    s = {**DEFAULTS, **(cfg.get("llm_retry") or {})}
    s["retry_on"] = tuple(s["retry_on"])
    return s
