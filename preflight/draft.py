"""Optional pre-flight signal: a cheap draft SQL and its free BigQuery dry run.

The draft is the L1, reasoning-off SQL prompt on the main model (agent/context.sql_prompt). For questions
already run in the grid the LLM cache returns it with no new request; a new question costs one LLM call
(counted and rate limited by agent/llm.py) plus a free dry run (cached by SQL text).
"""
from __future__ import annotations

from agent import context as ctx
from agent.run import parse_sql_reply

DRAFT_LEVEL = "L1"


def make_draft(question: str, llm, dry_run, cached_only: bool = False) -> dict | None:
    """-> {"declined", "sql", "bytes", "dry_error", "input_tokens", "output_tokens", "cached"} or None
    (cached_only and not in the cache)."""
    prompt = ctx.sql_prompt(question, DRAFT_LEVEL)
    if cached_only:
        path = llm.cache_dir / f"{llm._key(llm.resolve_model(None), prompt, False, False)}.json"
        if not path.exists():
            return None
    r = llm.generate(prompt)
    sql, declined = parse_sql_reply(r.text)
    out = {"declined": declined, "sql": sql, "bytes": None, "dry_error": None, "input_tokens": r.input_tokens,
           "output_tokens": r.output_tokens + r.thinking_tokens, "cached": r.cached}
    if sql and not declined and dry_run is not None:
        try:
            out["bytes"] = int(dry_run(sql))
        except Exception as e:  # noqa: BLE001  a failed dry run is itself a signal
            out["dry_error"] = f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"
    return out
