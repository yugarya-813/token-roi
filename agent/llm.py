"""Gemini wrapper. Every call: cache -> daily cap -> rate limit -> call_with_retry.

generate() returns LLMResult with text and token counts (input, output, thinking) and latency.
- Cache: keyed by model + settings + prompt text (cache/llm/), so a rerun never repeats a call.
  A cache hit returns the tokens and latency measured on the original call, with cached=True.
- Daily cap: llm_daily_call_cap real calls per UTC day, counted from logs/llm_calls.jsonl.
- Rate limit: at most llm_rate_limit_rpm real calls per minute from this process.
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


def _today() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


class LLM:
    def __init__(self, cfg: dict | None = None, client=None, cache_dir: Path | None = None,
                 ledger_path: Path | None = None, sleep=time.sleep, clock=time.monotonic, log=print):
        self.cfg = cfg or load_config()
        self.cache_dir = cache_dir or resolve("cache/llm")
        self.ledger_path = ledger_path or resolve("logs/llm_calls.jsonl")
        self.daily_cap = int(self.cfg.get("llm_daily_call_cap", 200))
        rpm = float(self.cfg.get("llm_rate_limit_rpm", 10))
        self.min_interval = 60.0 / rpm if rpm > 0 else 0.0
        self.retry = retry_settings(self.cfg)
        self.thinking_off_map = dict(self.cfg.get("llm_thinking_off") or {})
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

    def _key(self, model: str, prompt: str, reasoning: bool, json_mode: bool) -> str:
        blob = json.dumps({"model": model, "reasoning": reasoning, "json": json_mode, "prompt": prompt,
                           "thinking_off": None if reasoning else self.thinking_off(model)},
                          sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()

    def calls_today(self) -> int:
        if not self.ledger_path.exists():
            return 0
        today = _today()
        return sum(1 for line in self.ledger_path.read_text(encoding="utf-8").splitlines()
                   if line.strip() and json.loads(line)["day"] == today)

    def _ledger_add(self, r: LLMResult) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        row = {"day": _today(), "at": dt.datetime.now(dt.timezone.utc).isoformat(), "model": r.model,
               "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
               "thinking_tokens": r.thinking_tokens}
        with open(self.ledger_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")

    def _config(self, model: str, reasoning: bool, json_mode: bool):
        from google.genai import types
        kw = {}
        if not reasoning:
            kw["thinking_config"] = types.ThinkingConfig(**self.thinking_off(model))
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
        resp = call_with_retry(
            lambda: self.client.models.generate_content(model=name, contents=prompt, config=config),
            label=name, sleep=self._sleep, log=self._log, **self.retry)
        latency = int((time.perf_counter() - t0) * 1000)
        self._last_call = self._clock()

        u = resp.usage_metadata
        r = LLMResult(text=resp.text or "", model=name,
                      input_tokens=int(getattr(u, "prompt_token_count", 0) or 0),
                      output_tokens=int(getattr(u, "candidates_token_count", 0) or 0),
                      thinking_tokens=int(getattr(u, "thoughts_token_count", 0) or 0),
                      latency_ms=latency)
        self._ledger_add(r)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({k: v for k, v in asdict(r).items() if k != "cached"}), encoding="utf-8")
        return r
