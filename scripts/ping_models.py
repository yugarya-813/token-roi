"""Send "say hi" to each Gemini model in config.yaml; print reply and token counts.

    python scripts/ping_models.py

Reads GEMINI_API_KEY from the environment (or .env). Never prints the key.
If a model fails, lists the models this key can use for generateContent.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.config import load_config, load_env  # noqa: E402
from common.retry import call_with_retry, retry_settings  # noqa: E402


def scrub(text: str, key: str) -> str:
    return text.replace(key, "***") if key else text


def main() -> int:
    load_env()
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        print("GEMINI_API_KEY is not set (env or .env).")
        return 2
    from google import genai

    client = genai.Client(api_key=key)
    cfg = load_config()
    retry = retry_settings(cfg)
    models = {k: v for k, v in cfg["models"].items() if not k.endswith("ollama")}
    failed = []
    for role, name in models.items():
        try:
            r = call_with_retry(lambda: client.models.generate_content(model=name, contents="say hi"),
                                label=name, **retry)
            u = r.usage_metadata
            print(f"OK   {role:<8} {name:<28} reply={(r.text or '').strip()[:60]!r}  "
                  f"in={u.prompt_token_count} out={u.candidates_token_count} "
                  f"thinking={u.thoughts_token_count or 0} total={u.total_token_count}")
        except Exception as e:  # noqa: BLE001
            failed.append(role)
            print(f"FAIL {role:<8} {name:<28} {type(e).__name__}: {scrub(str(e), key)[:200]}")
    if failed:
        print("\nModels available to this key for generateContent:")
        for m in client.models.list():
            if "generateContent" in (m.supported_actions or []):
                print("  ", m.name.removeprefix("models/"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
