from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from agent.llm import LLM, DailyCapReached

CFG = {"models": {"main": "gemini-3.5-flash-lite", "compare": "gemini-3.8-flash"},
       "llm_thinking_off": {"default": {"thinking_level": "minimal"}, "gemini-3.8-flash": {"thinking_level": "low"}},
       "llm_daily_call_cap": 3, "llm_rate_limit_rpm": 30,
       "llm_retry": {"max_attempts": 3, "base_delay_s": 1, "max_delay_s": 5, "retry_on": [429, 503]}}


class ApiErr(Exception):
    def __init__(self, code):
        super().__init__(str(code))
        self.code = code


def _resp(text="hi", i=10, o=3, t=0):
    return SimpleNamespace(text=text, usage_metadata=SimpleNamespace(
        prompt_token_count=i, candidates_token_count=o, thoughts_token_count=t))


@pytest.fixture
def make(tmp_path):
    def mk(side_effect=None, cfg=CFG):
        client = MagicMock()
        client.models.generate_content.side_effect = side_effect or (lambda **kw: _resp())
        sleeps = []
        clock = iter(range(0, 10_000, 1))
        llm = LLM(cfg, client=client, cache_dir=tmp_path / "cache", ledger_path=tmp_path / "calls.jsonl",
                  sleep=sleeps.append, clock=lambda: next(clock), log=lambda m: None)
        return llm, client, sleeps
    return mk


def test_tokens_and_model(make):
    llm, client, _ = make(lambda **kw: _resp("SELECT 1", 120, 15, 7))
    r = llm.generate("p")
    assert (r.text, r.model, r.input_tokens, r.output_tokens, r.thinking_tokens, r.cached) == \
        ("SELECT 1", "gemini-3.5-flash-lite", 120, 15, 7, False)
    assert llm.generate("p", model="compare").model == "gemini-3.8-flash"


def test_reasoning_off_uses_minimal_thinking(make):
    llm, client, _ = make()
    llm.generate("p", reasoning=False, json_mode=True)
    cfg = client.models.generate_content.call_args.kwargs["config"]
    assert cfg.thinking_config.thinking_level.value.lower() == "minimal"
    assert cfg.response_mime_type == "application/json"
    llm.generate("p2", reasoning=True)
    assert client.models.generate_content.call_args.kwargs["config"].thinking_config.thinking_level is not None
    llm.generate("p3", model="compare")
    cfg = client.models.generate_content.call_args.kwargs["config"]
    assert cfg.thinking_config.thinking_level.value.lower() == "low"


def test_cache_never_repeats_a_call(make):
    llm, client, _ = make()
    a = llm.generate("same prompt")
    b = llm.generate("same prompt")
    assert client.models.generate_content.call_count == 1
    assert b.cached and (b.input_tokens, b.text) == (a.input_tokens, a.text)
    llm.generate("same prompt", reasoning=True)  # different settings -> new call
    assert client.models.generate_content.call_count == 2


def test_reasoning_off_cache_key_unchanged(make):
    """Adding the reasoning-on setting must not invalidate existing reasoning-off cache entries."""
    import hashlib
    import json as _json
    llm, _, _ = make()
    old = hashlib.sha256(_json.dumps({"model": "m", "reasoning": False, "json": True, "prompt": "p",
                                      "thinking_off": {"thinking_level": "minimal"}}, sort_keys=True).encode()).hexdigest()
    assert llm._key("m", "p", False, True) == old


def test_retry_on_503(make):
    errs = [ApiErr(503), ApiErr(503)]

    def fn(**kw):
        if errs:
            raise errs.pop(0)
        return _resp()
    llm, client, sleeps = make(fn)
    assert llm.generate("p").text == "hi"
    assert client.models.generate_content.call_count == 3 and len(sleeps) >= 2


def test_daily_cap(make):
    llm, client, _ = make()
    for i in range(3):
        llm.generate(f"p{i}")
    assert llm.calls_today() == 3
    with pytest.raises(DailyCapReached):
        llm.generate("p-new")
    assert llm.generate("p0").cached  # cached calls still allowed


def test_rate_limit_waits(make):
    llm, _, sleeps = make()
    llm.generate("a")
    llm.generate("b")
    assert sleeps and 0 < sleeps[-1] <= 2.0  # 30 rpm -> 2 s apart


def test_daily_cap_uses_pacific_day(tmp_path):
    import datetime as dt
    import json as _json
    ledger = tmp_path / "calls.jsonl"
    # 07:30 UTC Dec 19 = 23:30 Pacific Dec 18; 08:30 UTC Dec 19 = 00:30 Pacific Dec 19
    rows = [{"day": "2026-12-19", "at": "2026-12-19T07:30:00+00:00"},
            {"day": "2026-12-19", "at": "2026-12-19T08:30:00+00:00"},
            {"day": "2026-12-19", "at": "2026-12-19T09:00:00+00:00"}]
    ledger.write_text("\n".join(_json.dumps(r) for r in rows) + "\n")
    now = dt.datetime(2026, 12, 19, 10, 0, tzinfo=dt.timezone.utc)  # 02:00 Pacific Dec 19
    llm = LLM(CFG, client=MagicMock(), cache_dir=tmp_path / "c", ledger_path=ledger, now=lambda: now)
    assert llm.calls_today() == 2 and llm.calls_left_today() == CFG["llm_daily_call_cap"] - 2


def test_failed_attempts_count_toward_cap(make):
    errs = [ApiErr(503)]

    def fn(**kw):
        if errs:
            raise errs.pop(0)
        return _resp()
    llm, _, _ = make(fn)
    llm.generate("p")
    assert llm.calls_today() == 2  # one failed + one successful request


def test_reasoning_on_uses_high_thinking(make):
    llm, client, _ = make()
    llm.generate("p", reasoning=True)
    cfg = client.models.generate_content.call_args.kwargs["config"]
    assert cfg.thinking_config.thinking_level.value.lower() == "high"
