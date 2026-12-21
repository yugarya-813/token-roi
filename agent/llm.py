"""Gemini wrapper. Every call: cache -> daily cap -> rate limit -> call_with_retry.

generate() returns LLMResult with text and token counts (input, output, thinking) and latency.
- Cache: keyed by model + settings + prompt text (cache/llm/), so a rerun never repeats a call.
  A cache hit returns the tokens and latency measured on the original call, with cached=True.
- Daily cap: llm_daily_call_cap requests per Pacific day (the free tier resets at midnight Pacific),
  counted from logs/llm_calls.jsonl. Every request attempt counts, including retries and failures.
- Rate limit: at most llm_rate_limit_rpm real calls per minute from this process.
- Reasoning on: per-model llm_thinking_on (default thinking_level=high).
- Reasoning off: per-model setting in config llm_thinking_off (default thinking_level=minimal;
  Gemini 3.x rejects thinking_budget=0). Reasoning on: the model's default thinking.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from common.config import load_config, load_env, resolve
from common.retry import call_with_retry, retry_settings


class DailyCapReached(RuntimeError):
    pass


@dataclass
class LLMResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    thinking_tokens: int
    latency_ms: int
    cached: bool = False


PACIFIC = ZoneInfo("America/Los_Angeles")


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def pacific_day(ts: dt.datetime) -> str:
    return ts.astimezone(PACIFIC).strftime("%Y-%m-%d")


class LLM:
    def __init__(self, cfg: dict | None = None, client=None, cache_dir: Path | None = None,
                 ledger_path: Path | None = None, sleep=time.sleep, clock=time.monotonic, log=print,
                 now=_utcnow):
        self.cfg = cfg or load_config()
        self.cache_dir = cache_dir or resolve("cache/llm")
        self.ledger_path = ledger_path or resolve("logs/llm_calls.jsonl")
        self.daily_cap = int(self.cfg.get("llm_daily_call_cap", 200))
        rpm = float(self.cfg.get("llm_rate_limit_rpm", 10))
        self.min_interval = 60.0 / rpm if rpm > 0 else 0.0
        self.retry = retry_settings(self.cfg)
        self.thinking_off_map = dict(self.cfg.get("llm_thinking_off") or {})
        self.thinking_on_map = dict(self.cfg.get("llm_thinking_on") or {})
        self._now = now
        self._client = client
        self._sleep, self._clock, self._log = sleep, clock, log
        self._last_call: float | None = None

    @property
    def client(self):
        if self._client is None:
            load_env()
            key = os.environ.get("GEMINI_API_KEY", "")
            if not key:
                raise RuntimeError("GEMINI_API_KEY is not set (env or .env).")
            from google import genai
            self._client = genai.Client(api_key=key)
        return self._client

    def resolve_model(self, model: str | None) -> str:
        models = self.cfg["models"]
        if model is None:
            return models["main"]
        return models.get(model, model)

    # ------------------------------------------------------------ cache + ledger
    def thinking_off(self, model: str) -> dict:
        m = self.thinking_off_map
        return dict(m.get(model) or m.get("default") or {"thinking_level": "minimal"})

    def thinking_on(self, model: str) -> dict:
        m = self.thinking_on_map
        return dict(m.get(model) or m.get("default") or {"thinking_level": "high"})

    def _key(self, model: str, prompt: str, reasoning: bool, json_mode: bool) -> str:
        d = {"model": model, "reasoning": reasoning, "json": json_mode, "prompt": prompt,
             "thinking_off": None if reasoning else self.thinking_off(model)}
        if reasoning:  # added only for reasoning-on, so existing reasoning-off cache keys stay valid
            d["thinking_on"] = self.thinking_on(model)
        blob = json.dumps(d, sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()

    def calls_today(self) -> int:
        """Requests made in the current Pacific day (from each row's UTC `at` timestamp)."""
        if not self.ledger_path.exists():
            return 0
        today = pacific_day(self._now())
        n = 0
        for line in self.ledger_path.read_text(encoding="utf-8").splitlines():
            if line.strip() and pacific_day(dt.datetime.fromisoformat(json.loads(line)["at"])) == today:
                n += 1
        return n

    def calls_left_today(self) -> int:
        return max(0, self.daily_cap - self.calls_today())

    def _ledger_add(self, row: dict) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        now = self._now()
        row = {"day": pacific_day(now), "at": now.isoformat(), **row}
        with open(self.ledger_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")

    def _config(self, model: str, reasoning: bool, json_mode: bool):
        from google.genai import types
        kw = {}
        kw["thinking_config"] = types.ThinkingConfig(
            **(self.thinking_on(model) if reasoning else self.thinking_off(model)))
        if json_mode:
            kw["response_mime_type"] = "application/json"
        return types.GenerateContentConfig(**kw) if kw else None

    # ------------------------------------------------------------ call
    def generate(self, prompt: str, model: str | None = None, reasoning: bool = False,
                 json_mode: bool = False) -> LLMResult:
        name = self.resolve_model(model)
        path = self.cache_dir / f"{self._key(name, prompt, reasoning, json_mode)}.json"
        if path.exists():
            return LLMResult(**{**json.loads(path.read_text(encoding="utf-8")), "cached": True})
        if self.calls_today() >= self.daily_cap:
            raise DailyCapReached(f"{self.daily_cap} LLM calls already made today (llm_daily_call_cap)")
        if self._last_call is not None and self.min_interval:
            wait = self.min_interval - (self._clock() - self._last_call)
            if wait > 0:
                self._sleep(wait)

        config = self._config(name, reasoning, json_mode)
        t0 = time.perf_counter()

        def attempt():
            if self.calls_today() >= self.daily_cap:
                raise DailyCapReached(f"{self.daily_cap} LLM requests already made today (llm_daily_call_cap)")
            row = {"model": name, "ok": False}
            try:
                out = self.client.models.generate_content(model=name, contents=prompt, config=config)
                u = out.usage_metadata
                row.update(ok=True, input_tokens=int(getattr(u, "prompt_token_count", 0) or 0),
                           output_tokens=int(getattr(u, "candidates_token_count", 0) or 0),
                           thinking_tokens=int(getattr(u, "thoughts_token_count", 0) or 0))
                return out
            finally:  # every request counts toward the free-tier daily limit, failed ones too
                self._ledger_add(row)

        resp = call_with_retry(attempt, label=name, sleep=self._sleep, log=self._log, **self.retry)
        latency = int((time.perf_counter() - t0) * 1000)
        self._last_call = self._clock()

        u = resp.usage_metadata
        r = LLMResult(text=resp.text or "", model=name,
                      input_tokens=int(getattr(u, "prompt_token_count", 0) or 0),
                      output_tokens=int(getattr(u, "candidates_token_count", 0) or 0),
                      thinking_tokens=int(getattr(u, "thoughts_token_count", 0) or 0),
                      latency_ms=latency)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({k: v for k, v in asdict(r).items() if k != "cached"}), encoding="utf-8")
        return r

    def count_tokens(self, text: str, model: str | None = None) -> int:
        """Exact input token count from Gemini countTokens. Cached by model + text (cache/llm/count_*).
        Google's docs do not say whether countTokens counts against the free-tier daily request limit,
        so each real request is logged in the ledger (kind=count_tokens) and counts toward our daily cap."""
        name = self.resolve_model(model)
        key = hashlib.sha256(json.dumps({"count_tokens": name, "text": text}, sort_keys=True).encode()).hexdigest()
        path = self.cache_dir / f"count_{key}.json"
        if path.exists():
            return int(json.loads(path.read_text(encoding="utf-8"))["total_tokens"])
        if self.calls_today() >= self.daily_cap:
            raise DailyCapReached(f"{self.daily_cap} LLM requests already made today (llm_daily_call_cap)")

        def attempt():
            if self.calls_today() >= self.daily_cap:
                raise DailyCapReached(f"{self.daily_cap} LLM requests already made today (llm_daily_call_cap)")
            row = {"model": name, "ok": False, "kind": "count_tokens"}
            try:
                out = self.client.models.count_tokens(model=name, contents=text)
                row["ok"] = True
                return out
            finally:
                self._ledger_add(row)

        resp = call_with_retry(attempt, label=f"{name} count_tokens", sleep=self._sleep, log=self._log, **self.retry)
        n = int(resp.total_tokens)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"model": name, "total_tokens": n}), encoding="utf-8")
        return n
