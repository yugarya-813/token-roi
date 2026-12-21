"""Exact SQL-prompt input tokens per context level, with as few countTokens requests as possible.

The SQL prompt is a fixed text per level with the question appended at the end
(agent/context.sql_prompt), so  tokens(prompt) = base(level) + tokens(question)  up to a token or two
at the join. base(level) is counted once (4 requests, cached); a new question then needs 1 request.
For questions already run, the LLM cache holds the exact prompt token count from the real call (0 requests).
"""
from __future__ import annotations

import json
from pathlib import Path

from agent import context as ctx
from common.config import load_config, resolve

LEVELS = ctx.LEVELS


def cached_prompt_tokens(question: str, level: str, *, model: str | None = None, cfg: dict | None = None,
                         cache_dir: Path | None = None) -> int | None:
    """Exact input tokens of the reasoning-off SQL prompt from the LLM cache, or None if never run."""
    from agent.llm import LLM
    cfg = cfg or load_config()
    llm = LLM(cfg, client=object(), cache_dir=cache_dir or resolve("cache/llm"), log=lambda *_: None)
    name = llm.resolve_model(model)
    path = llm.cache_dir / f"{llm._key(name, ctx.sql_prompt(question, level), False, False)}.json"
    if not path.exists():
        return None
    return int(json.loads(path.read_text(encoding="utf-8"))["input_tokens"])


class PromptTokens:
    """prompt_tokens(question, level) = base(level) + count(question); count via LLM.count_tokens."""

    def __init__(self, count=None, offset: dict[str, float] | None = None):
        if count is None:
            from agent.llm import LLM
            count = LLM().count_tokens
        self.count = count
        self.offset = dict(offset or {})  # learned join correction per level (exact - (base + count))
        self._base: dict[str, int] = {}
        self._q: dict[str, int] = {}

    def base(self, level: str) -> int:
        if level not in self._base:
            self._base[level] = self.count(ctx.sql_prompt("", level))
        return self._base[level]

    def question(self, text: str) -> int:
        if text not in self._q:
            self._q[text] = self.count(text)
        return self._q[text]

    def __call__(self, question: str, level: str) -> int:
        return int(round(self.base(level) + self.question(question) + self.offset.get(level, 0.0)))
