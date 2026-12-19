"""Load config.yaml once. Environment variables may override a few values."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.yaml"


@lru_cache(maxsize=1)
def load_config(path: str | os.PathLike | None = None) -> dict[str, Any]:
    with open(path or CONFIG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    env_project = os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
    if env_project:
        cfg["bigquery"]["project_id"] = env_project
    return cfg


def resolve(rel: str | os.PathLike) -> Path:
    """Turn a config path (relative to repo root) into an absolute path."""
    p = Path(rel)
    return p if p.is_absolute() else ROOT / p
